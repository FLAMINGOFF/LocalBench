"""Smoke-test the relocated app using its own Python and a clean home."""

import json
import os
import plistlib
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

import numpy
import psutil
import sentencepiece
import tokenizers

import localbench


def verify():
    contents = Path(sys.argv[1]).resolve(strict=True) / "Contents"
    manifest = plistlib.loads((contents / "Info.plist").read_bytes())
    gui = contents / "MacOS" / manifest["CFBundleExecutable"]
    cli = contents / "MacOS/localbench"
    runtime = contents / "Resources/runtime"
    assert gui.is_file() and not gui.samefile(cli)
    # /var is a symlink to /private/var. The interpreter and imported
    # modules can legitimately use different spellings of the same path.
    assert Path(sys.executable).resolve(strict=True).is_relative_to(runtime), sys.executable
    assert sys.flags.isolated and sys.dont_write_bytecode
    for module in (localbench, numpy, psutil, sentencepiece, tokenizers):
        location = Path(module.__file__).resolve(strict=True)
        assert location.is_relative_to(runtime), (module.__name__, location, runtime)
    doctor = json.loads(Path(sys.argv[2]).read_text())
    assert doctor["version"] == manifest["CFBundleShortVersionString"] == localbench.__version__
    assert doctor["mlx_lm"] == metadata.version("mlx") == metadata.version("mlx-metal") == "0.32.2"
    mlx = runtime / "lib/python3.12/site-packages/mlx/lib"
    assert (mlx / "libmlx.dylib").is_file() and (mlx / "mlx.metallib").is_file()
    if doctor["metal"]:
        import mlx.core as mx
        from mlx_lm import load, stream_generate
        assert callable(load) and callable(stream_generate)
        assert mx.sum(mx.array([1, 2])).item() == 3
        print("MLX Metal smoke test passed")
    else:
        print("No Metal device. Verified MLX files and versions, skipped GPU execution.")

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    signer = Ed25519PrivateKey.generate()
    signer.public_key().verify(signer.sign(b"lb-smoke"), b"lb-smoke")
    from localbench.endpoints import _llama_server
    server = Path(_llama_server())
    assert server.samefile(contents / "Resources/llama/llama-server")
    subprocess.run([server, "--version"], check=True, timeout=30)
    env = dict(os.environ, LOCALBENCH_HOME=str(Path.home() / "lab-check"))
    request = [cli, "lab", "--backend", "demo", "--model", "demo:a", "--quant-sweep", "--json"]
    for suite in ("performance", "stress", "math", "logic", "code", "long", "vision", "tools", "agent", "custom",
                  "startup", "soak", "embedding", "reranker", "hallucination", "instruction", "structured", "memory"):
        request += ["--suite", suite]
    request += ["--dataset", str(Path(__file__).resolve().parents[2] / "examples/sample.jsonl")]
    output = subprocess.check_output(request, env=env, timeout=90)
    end = json.loads(output.splitlines()[-1])
    assert end["status"] == "complete" and end["completed"] == end["total"] == 108
    report = json.loads(subprocess.check_output(
        [cli, "lab-show", end["run"], "--json", "--language", "en", "--out", Path.home() / "lab-exports"], env=env, timeout=30))
    assert report["synthetic"] and len(report["rows"]) == 36
    assert Path(report["html"]).is_file() and Path(report["json"]).is_file()
    assert '<html lang="en">' in Path(report["html"]).read_text()
    assert Path(report["csv"]).read_text(encoding="utf-8-sig").startswith("run,created,")
    sensors = json.loads(subprocess.check_output([cli, "telemetry", "--json"], env=env, timeout=30))
    assert 0 <= sensors["cpu_pct"] <= 100 and sensors["memory_total_bytes"] > 0
    history = json.loads(subprocess.check_output(
        [cli, "insights", "--language", "en", "--json"], env=env, timeout=30))
    assert "M5" in history["families"] and not history["records"]
    plan = json.loads(subprocess.check_output(
        [cli, "lab-preview", "--backend", "demo", "--model", "demo:a", "--suite", "prefill",
         "--batches", "1,2", "--contexts", "1024,2048", "--json"], env=env, timeout=30))
    assert plan["rounds"] == 12
    subprocess.run([cli, "checkup-protocol", "--json"], check=True, env=env, timeout=30, stdout=subprocess.PIPE)
    inventory = json.loads((contents / "Resources/LocalBench.cdx.json").read_text())
    assert inventory["metadata"]["component"]["version"] == localbench.__version__
    components = {item["name"] for item in inventory["components"]}
    assert {"CPython", "llama.cpp", "mlx", "mlx-lm", "numpy", "cryptography"} <= components
    assert (contents / "Resources/Third-Party Notices.txt").stat().st_size > 1024
    assert os.access(contents / "Resources/localbench-hardware", os.X_OK)
    def bundled(*args):
        return json.loads(subprocess.check_output([cli, *args, "--json"], env=env, timeout=30))
    widget = contents / "PlugIns/LocalBenchWidget.appex/Contents"
    assert os.access(widget / "MacOS/LocalBenchWidget", os.X_OK)
    assert plistlib.loads((widget / "Info.plist").read_bytes())["CFBundleVersion"] == localbench.__version__
    assert len(bundled("standards")["standards"]) >= 19
    assert bundled("recovery")["unreadable"] == []
    manifest = Path(__file__).resolve().parents[2] / "examples/receipt-plugin.json"
    plugin = bundled("plugin", "install", manifest)
    assert bundled("plugin", "preview", plugin["name"], "--backend", "demo", "--model", "demo:a")["cases"] == 2
    preview = bundled("optimize", "--backend", "demo", "--model", "demo:a", "--dry-run")
    assert preview["status"] == "preview" and preview["plan"]["requests"] > 0
    archive = Path.home() / "relocated.zip"
    restored = Path.home() / "restored data"
    summary = bundled("backup", "--out", archive)
    assert summary["count"] > 0 and bundled("restore", archive, "--into", restored)["count"] == summary["count"]
    env["LOCALBENCH_HOME"] = str(restored)
    assert len(bundled("lab-show", end["run"])["rows"]) == 36
    print("Verified component inventory, optimizer, backup and restored results in relocated app")
    print("Verified 36 Lab rows, Ed25519, telemetry, planning, checkup, insights, CSV and English HTML in relocated app")

    # A fresh app launches doctor and then asks the CLI for its SQLite history.
    # CI runs as a disposable user. Don't open a window on a developer's Mac.
    if os.environ.get("LOCALBENCH_TEST_GUI") == "1":
        state = Path.home() / "gui-state"
        env = dict(os.environ, LOCALBENCH_HOME=str(state), PYTHONHOME="/invalid")
        with subprocess.Popen([gui], cwd=Path.home(), env=env) as app:
            try:
                for _ in range(300):
                    if app.poll() is not None:
                        raise RuntimeError(f"Unexpected application exit {app.returncode}")
                    if (state / "history.sqlite3").is_file():
                        print("The installed SwiftUI app started its bundled CLI.")
                        break
                    time.sleep(.1)
                else:
                    raise RuntimeError("App did not initialize history within 30 seconds")
            finally:
                app.terminate()
                try:
                    app.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    app.kill()


if __name__ == "__main__":
    verify()
