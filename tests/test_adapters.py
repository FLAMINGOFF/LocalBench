"""Offline adapter contract tests. No MLX, Ollama, network or weights required."""

import hashlib
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import psutil

from localbench import adapters
from localbench.adapters import ollama, worker


class TestLocalMLX(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "config.json").write_text('{"model_type":"llama"}')
        (self.root / "tokenizer_config.json").write_text('{"chat_template":"v1"}')
        (self.root / "tokenizer.json").write_bytes(b"{}")
        header = json.dumps(dict(
            one=dict(dtype="U8", shape=[3], data_offsets=[0, 3]),
            two=dict(dtype="U8", shape=[4], data_offsets=[3, 7]))).encode()
        header += b" " * (-len(header) % 8)
        self.weights = len(header).to_bytes(8, "little") + header + b"weights"
        (self.root / "model-1.safetensors").write_bytes(self.weights)
        (self.root / "model-other.safetensors").write_bytes(b"unused")
        self.index = self.root / "model.safetensors.index.json"
        self.index.write_text(json.dumps({"weight_map": dict.fromkeys(
            ["one", "two"], "model-1.safetensors")}))

    def test_t03_missing_custom_or_nonlocal(self):
        with self.assertRaises(ValueError):
            adapters.inspect_model(str(self.root / "missing"))
        with self.assertRaises(ValueError):
            adapters.inspect_model("https://example.invalid/model")
        for name in ("missing.safetensors", "../model-1.safetensors", "model-2.safetensors"):
            self.index.write_text(json.dumps({"weight_map": {"one": name}}))
            with self.assertRaises(ValueError):
                adapters.inspect_model(str(self.root))
        config = self.root / "config.json"
        config.write_text('{"model_type":"llama","model_file":"custom.py"}')
        with self.assertRaisesRegex(ValueError, "自定义代码"):
            adapters.inspect_model(str(self.root))

    def test_only_selected_shards_are_locked(self):
        with patch.dict(os.environ, LOCALBENCH_MLX_PATH=str(self.root)):
            self.assertIn({"name": str(self.root.resolve()), "backend": "mlx"}, adapters.discover_mlx())
        config = adapters.inspect_model(str(self.root))
        self.assertEqual(json.loads(json.dumps(config)), config)
        self.assertEqual(config["weights"], len(self.weights))
        self.assertEqual(config["tensors"]["dtype_bytes"], {"U8": 7})
        self.assertEqual(set(config["shards"]), {"model-1.safetensors"})
        (self.root / "tokenizer_config.json").write_text('{"chat_template":"different"}')
        self.assertNotEqual(adapters.inspect_model(str(self.root))["digest"], config["digest"])
        adapter = adapters.open_backend(dict(config, errors=[]), self.fail)
        self.addCleanup(adapter.close)
        with self.assertRaises(adapters.DriftError):
            adapter.start()

    def test_damaged_shard(self):
        (self.root / "model-1.safetensors").write_bytes(self.weights[:-1])
        with self.assertRaisesRegex(ValueError, "张量数据不完整"):
            adapters.inspect_model(str(self.root))

    def test_worker_uses_isolated_read_only_interpreter(self):
        config = adapters.inspect_model(str(self.root))
        adapter = adapters.open_backend(dict(config, errors=[]), self.fail)
        self.addCleanup(adapter.close)
        with (patch.object(adapter, "launch") as launch,
              patch.object(adapter, "_read", return_value={"type": "ready"})):
            adapter.start()
        argv, env = launch.call_args.args
        self.assertEqual(argv[:4], [sys.executable, "-I", "-B", "-u"])
        self.assertEqual(Path(argv[4]).name, "worker.py")
        self.assertEqual(env["HF_HUB_OFFLINE"], "1")
        self.assertEqual(env["HF_HOME"], str(Path(adapter.directory.name) / "hf"))

    def test_t08_worker_stream(self):
        tokenizer = SimpleNamespace(
            has_thinking=True, has_chat_template=True,
            rfind_think_start=lambda ids: -1, rfind_think_end=lambda ids: -1,
            think_start_tokens=(1, 2), think_end_tokens=(4,),
            apply_chat_template=Mock(return_value=[1, 2, 3]),
        )
        def generate(model, tokenizer, **kwargs):
            kwargs["prompt_progress_callback"](3, 3)
            for index, text in enumerate(("<", "think>", "reason", "</think>", "正文"), 1):
                yield SimpleNamespace(text=text, token=index, prompt_tokens=3, generation_tokens=index,
                                      prompt_tps=84, generation_tps=20, finish_reason="stop")

        mx = Mock()
        mx.get_peak_memory.return_value = 4242
        lm = SimpleNamespace(load=Mock(return_value=(None, tokenizer)), stream_generate=generate)
        modules = {"mlx": SimpleNamespace(core=mx), "mlx.core": mx, "mlx_lm": lm,
                   "mlx_lm.sample_utils": SimpleNamespace(make_sampler=Mock())}
        options = dict(seed=11, temperature=0, max_tokens=256, context=8192, prefill_step_size=512)
        with patch.dict(sys.modules, modules):
            adapter = adapters.open_backend({"backend": "mlx"}, self.fail)
            adapter.conn, remote = socket.socketpair()
            adapter.stream = adapter.conn.makefile("rb")
            adapter.conn.settimeout(2)
            thread = threading.Thread(target=worker.run, args=(remote, self.root), daemon=True)
            thread.start()
            try:
                self.assertEqual(adapter._read()["type"], "ready")
                self.assertFalse(lm.load.call_args.kwargs["trust_remote_code"])
                self.assertTrue(lm.load.call_args.kwargs["tokenizer_config"]["local_files_only"])
                self.assertEqual(adapter.count("提示"), 3)
                parts = list(adapter.generate("提示", dict(options, timeout=2)))
                self.assertEqual([p["type"] for p in parts],
                                 ["progress", *(["thinking"] * 4), "text", "done"])
                self.assertEqual(parts[-1]["thinking_tokens"], 4)
                self.assertEqual(parts[-1]["peak_memory"], 4242)
                self.assertFalse(parts[-1]["truncated"])
                self.assertEqual(parts[-1]["cache_hits"], 0)
            finally:
                adapter.close()
                thread.join(1)
                remote.close()


def make_store(path):
    blobs = path / "blobs"
    blobs.mkdir()
    def blob(content, kind):
        key = hashlib.sha256(content).hexdigest()
        (blobs / ("sha256-" + key)).write_bytes(content)
        return dict(digest="sha256:" + key, size=len(content),
                    mediaType="application/vnd.ollama.image." + kind)

    model = blob(b"mock weights", "model")
    config = blob(b"{}", "config")
    raw = json.dumps(dict(config=config, layers=[model, model])).encode()
    tag = path / "manifests/registry.ollama.ai/library/test/latest"
    tag.parent.mkdir(parents=True)
    tag.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


# Stand-in for the private 'ollama serve' binary. Only accepts the minimal
# sequence required for discovery, support probes, inference, and unloading.
SERVICE = r'''
import faulthandler, hashlib, json, os, sys
from pathlib import Path
trace = Path(__file__).with_suffix(".startup").open("w")
faulthandler.dump_traceback_later(3, file=trace)
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer

root = Path(os.environ["OLLAMA_MODELS"])
key = hashlib.sha256(next(root.glob("manifests/*/*/*/*")).read_bytes()).hexdigest()
assert os.environ["OLLAMA_NO_CLOUD"] == "1"
assert "HTTP_PROXY" not in os.environ
assert os.environ["OLLAMA_KV_CACHE_DISK_SIZE"] == "0"
assert os.environ["OLLAMA_NUM_PARALLEL"] == "1"
assert os.environ["OLLAMA_MAX_LOADED_MODELS"] == "1"
resident = []

class API(BaseHTTPRequestHandler):
    def do_GET(self):
        global resident
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        kind = self.path.split("/")[-1]
        if kind == "status" and OFFLINE is None:
            self.send_error(404)
            return
        body = dict(status={"cloud":{"disabled":OFFLINE}}, version={"version":"0.40.0"},
                    tags={"models":[{"name":"test:latest","digest":key}]},
                    show={"manifests":[{"digest":key,"selected":True,"runner":"ggml"}],
                          "template":"chat", "model_info":{"llama.context_length":128000},
                          "details":{"family":"llama"}}, ps={"models":resident})
        if kind == "chat":
            assert data["think"] is False and data["runner"] == "ggml"
            assert data["truncate"] is False and data["shift"] is False
            assert data["options"]["num_predict"] == 256 and data["options"]["num_ctx"] == 8192
            resident = [{"digest":key, "runner":"ggml", "context_length":8192, "name":"test:latest"}]
            output = [{"message":{"thinking":"reason"}},{"message":{"content":"body"}},
                      {"done":True,"done_reason":"stop","eval_count":80,"eval_duration":2000000000,
                       "prompt_eval_cached_count":0,"prompt_eval_count":123}]
        elif kind == "generate":
            assert data["keep_alive"] == 0 and resident
            resident = []
            output = [{"done":True}]
        else:
            output = [body[kind]]
        self.send_response(200)
        self.end_headers()
        for line in output:
            self.wfile.write(json.dumps(line).encode() + b"\n")
            self.wfile.flush()
    do_POST = do_GET

host, port = os.environ["OLLAMA_HOST"].split(":")
assert host == "127.0.0.1"
# HTTPServer calls getfqdn on bind. Avoid reverse DNS in an offline test.
httpd = TCPServer((host, int(port)), API)
print("Ollama cloud disabled: true", file=sys.stderr, flush=True)
print(f"Listening on {host}:{port} (version 0.40.0)", file=sys.stderr, flush=True)
faulthandler.cancel_dump_traceback_later()
httpd.serve_forever()
'''


class TestLocalOllama(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.binary = root / "ollama"
        self.key = make_store(root)
        env = patch.dict(os.environ, OLLAMA_MODELS=str(root),
                         HTTP_PROXY="http://127.0.0.1:1",
                         PATH=str(root) + os.pathsep + os.getenv("PATH", ""))
        env.start()
        self.addCleanup(env.stop)
        self.install()
        # Fail fast with a useful step if the fixture itself cannot boot.
        timeout = patch.object(ollama, "STARTUP_TIMEOUT", 5)
        timeout.start()
        self.addCleanup(timeout.stop)
        self.addCleanup(self.diagnose_fixture)

    def diagnose_fixture(self):
        trace = self.binary.with_suffix(".startup")
        if trace.exists() and trace.stat().st_size:
            self.fail(trace.read_text())

    def install(self, offline=True):
        self.binary.write_text("#!" + sys.executable + " -u\nOFFLINE=" + str(offline) + "\n" + SERVICE)
        self.binary.chmod(0o700)

    def test_t03_no_cloud_or_remote(self):
        for name in ("test:cloud", "test-cloud", "test:latest-cloud", "test:cloud-x"):
            with self.assertRaises(ValueError):
                adapters.inspect_model(name)
        with self.assertRaises(ValueError):
            ollama._local({"remote_host": "https://example.invalid"})
        self.install(False)
        with self.assertRaisesRegex(RuntimeError, "离线"):
            adapters.inspect_model("test")

    def test_t03_old_ollama_does_not_hide_mlx(self):
        self.install(None)
        local = {"backend": "mlx", "name": "/local/model"}
        with patch.object(adapters, "discover_mlx", return_value=[local]):
            self.assertEqual(adapters.discover(), [local])
        with self.assertRaisesRegex(ollama.UnsupportedService, "status HTTP 404"):
            adapters.inspect_model("test")

    def test_discovery_still_surfaces_release_failure(self):
        with (patch.object(ollama.Ollama, "boot", side_effect=ollama.UnsupportedService),
              patch.object(ollama.Ollama, "close", return_value=False)):
            with self.assertRaisesRegex(RuntimeError, "释放失败"):
                adapters.discover()

    def test_t03_parent_and_selected_manifest_are_distinct(self):
        root = self.binary.parent
        path = root / "manifests/registry.ollama.ai/library/test/latest"
        child = root / "blobs" / ("sha256-" + self.key)
        child.write_bytes(path.read_bytes())
        path.write_bytes(json.dumps({"manifests": [{"digest": "sha256:" + self.key}]}).encode())
        parent = hashlib.sha256(path.read_bytes()).hexdigest()
        tag = {"name": "test:latest", "digest": self.key}
        show = {"manifests": [{"digest": self.key, "selected": True, "runner": "mlx"}]}
        config = ollama._config(tag, show, "0.40.0", root)
        self.assertEqual(config["digest"], parent)
        self.assertEqual(config["manifest_digest"], self.key)
        child.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            ollama._config(tag, show, "0.40.0", root)

    def test_t03_engine_and_manifest_drift(self):
        config = adapters.inspect_model("test")
        for field in ("engine", "manifest_digest"):
            adapter = adapters.open_backend(dict(config, **{field:"other"}), lambda r: None)
            try:
                with self.assertRaises(adapters.DriftError):
                    adapter.start()
            finally:
                self.assertTrue(adapter.close())

    def test_t04_private_stream_and_release(self):
        resources = []
        config = adapters.inspect_model("test")
        self.assertEqual(json.loads(json.dumps(config)), config)
        self.assertEqual(config["digest"], self.key)
        self.assertEqual(config["weights"], len(b"mock weights"))
        self.assertEqual(config["max_context"], 128000)
        adapter = adapters.open_backend(config, resources.append)
        try:
            self.assertFalse(adapter.start()["resident_before"])
            self.assertEqual(resources[0]["port"], adapter.port)
            with self.assertRaises(NotImplementedError):
                adapter.count("prompt")
            options = dict(context=8192, seed=1, max_tokens=256, temperature=0,
                           prefill_step_size=2048, timeout=2)
            chunks = list(adapter.generate("prompt", options))
            self.assertEqual([chunk["type"] for chunk in chunks],
                             ["thinking", "text", "stream_end", "done"])
            self.assertEqual(chunks[-1]["cache_hits"], 0)
            self.assertIsNone(chunks[-1]["truncated"])
            self.assertEqual(chunks[-1]["eval_duration"], 2_000_000_000)
        finally:
            self.assertTrue(adapter.close())
        self.assertFalse(psutil.pid_exists(resources[0]["pid"]))

    def test_two_quick_runs_no_leaks_or_raw_text(self):
        from localbench import capacity, engine, planning, simulation, storage

        store = storage.Store(":memory:")
        self.addCleanup(store.close)
        with (patch.object(capacity, "device", simulation.machine),
              patch.object(capacity, "baseline", simulation.machine),
              patch.object(capacity, "sample", simulation.machine),
              patch.object(capacity, "_subscribe", return_value=None)):
            plan = planning.make_plan("test", seed=14)
            for _ in range(2):
                run = store.create(plan, plan["baseline"])
                runner = engine.Runner(store, run, lambda event: None, calibrate=True)
                self.assertEqual(runner.execute(), "complete", store.data(run)["reason"])
                record = store.data(run)
                self.assertEqual(len(record["attempts"]), 7)
                self.assertTrue(all(r["normal"] for r in record["attempts"]))
                self.assertNotIn('"body"', json.dumps(record))
                self.assertFalse(store.outstanding())

    def test_t07_cancel_release(self):
        resources = []
        adapter = adapters.open_backend(adapters.inspect_model("test"), resources.append)
        try:
            adapter.start()
            adapter.cancel()
            adapter.cancel()
            with self.assertRaises(InterruptedError):
                next(adapter.generate("prompt", {}))
        finally:
            self.assertTrue(adapter.close())
        self.assertFalse(psutil.pid_exists(resources[0]["pid"]))

    def test_t10_metadata_guard_reaps_on_parent_pipe_eof(self):
        adapter = adapters.Ollama({"backend": "ollama"}, lambda record: None)
        try:
            adapter.boot()
            mode = "-I" if sys.flags.isolated else "-P"
            self.assertEqual(adapter.guard.args[:3], [sys.executable, mode, "-B"])
            folder = Path(adapter.directory.name)
            adapter.guard.stdin.close()
            adapter.proc.wait(timeout=5)
            self.assertEqual(adapter.guard.wait(timeout=10), 0)
            self.assertFalse(folder.exists())
        finally:
            adapter.close()

    def test_t10_foreign_pid(self):
        p = psutil.Process()
        for offset in (0, 100):
            resource = dict(kind="mlx", pid=p.pid, create_time=p.create_time() + offset,
                            token="invalid-token")
            self.assertFalse(adapters.recover(resource))
