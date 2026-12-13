"""Create a CycloneDX inventory from the actual selected wheels and bundled runtime."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def key(name):
    return re.sub("[-_.]+", "-", name).lower()


def component(name, version, purl, sha=None, license_name=None):
    item = {"type": "library", "name": name, "version": version, "purl": purl, "bom-ref": purl}
    if sha:
        assert re.fullmatch("[0-9a-f]{64}", sha)
        item["hashes"] = [{"alg": "SHA-256", "content": sha}]
    if license_name:
        item["licenses"] = [{"license": {"name": license_name}}]
    return item


def inventory(resources, receipt, python_sha, server_sha):
    import localbench

    names = {}
    for item in json.loads(receipt.read_text())["install"]:
        meta = item["metadata"]
        name = key(meta["name"])
        assert name not in names
        names[name] = (meta["version"], item["download_info"]["archive_info"]["hashes"]["sha256"])
    installed = {key(d.metadata["Name"]): d for d in metadata.distributions()}
    assert names.keys() == installed.keys(), names.keys() ^ installed.keys()
    parts = [
        component("CPython", platform.python_version(),
                  "pkg:generic/cpython@" + platform.python_version() + "?arch=arm64&os=darwin",
                  python_sha, "Python Software Foundation License"),
        component("llama.cpp", "b13171", "pkg:github/ggml-org/llama.cpp@b13171", server_sha, "MIT"),
    ]
    notices = [(resources / "Third-Party Notices.txt").read_text(encoding="utf8")]
    texts = {}

    def add(label, path):
        if path.is_file():
            data = path.read_text(encoding="utf8", errors="replace").strip()
            if data:
                texts.setdefault(data, []).append(label)

    if (resources / "Sparkle-LICENSE.txt").is_file():
        parts.append(component("Sparkle", "2.10.1", "pkg:github/sparkle-project/sparkle@2.10.1",
                               "1a856d2a9edb8e628de88121d7be04cf0e2167f8641650b78fca00b14244cf27", "MIT"))
        add("Sparkle 2.10.1", resources / "Sparkle-LICENSE.txt")
    add("llama.cpp", resources / "llama/LICENSE")
    for path in sorted((resources / "licenses").rglob("*")):
        add("Runtime · " + path.name, path)
    for name, (version, sha) in sorted(names.items()):
        dist = installed[name]
        assert dist.version == version
        declarations = dist.metadata.get_all("Classifier") or []
        license_name = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
        if len(license_name) > 160 or "\n" in license_name:
            texts.setdefault(license_name, []).append(name)
            license_name = ""
        if license_name in ("UNKNOWN", ""):
            license_name = ", ".join(c.split(" :: ")[-1] for c in declarations if c.startswith("License :: "))
        if not license_name and name in {"kernels", "sentencepiece", "tokenizers"}:
            license_name = "Apache-2.0"
        parts.append(component(name, version, f"pkg:pypi/{name}@{version}", sha, license_name))
        notices.append(f"\n{name} {version} · {license_name or 'See bundled distribution metadata and upstream terms'}")
        for file in dist.files or ():
            if re.match(r"(?i)^(licen[sc]e|notice|copying|copyright)([._-].*)?$", file.name):
                add(f"{name} {version} · {file.name}", Path(dist.locate_file(file)))
    for data, labels in texts.items():
        notices.extend(["\n\n" + " / ".join(labels), data])
    doc = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
           "metadata": {"component": {"type": "application", "name": "LocalBench",
                                      "version": localbench.__version__, "bom-ref": "localbench",
                                      "licenses": [{"license": {"id": "MIT"}}]}}, "components": parts}
    (resources / "LocalBench.cdx.json").write_text(json.dumps(doc, sort_keys=True, indent=2) + "\n")
    (resources / "Third-Party Notices.txt").write_text("\n".join(notices) + "\n", encoding="utf8")
    print("Recorded", len(parts), "resolved components and", len(texts), "license texts")


def receipt(image):
    def command(*args):
        return subprocess.check_output(args, text=True).strip()

    result = {"schema": 1, "repository": "FLAMINGOFF/LocalBench",
              "commit": command("git", "rev-parse", "HEAD"),
              "run_id": os.getenv("GITHUB_RUN_ID"), "run_attempt": os.getenv("GITHUB_RUN_ATTEMPT"),
              "workflow": os.getenv("GITHUB_WORKFLOW_REF"), "host": platform.platform(),
              "swift": command("xcrun", "swiftc", "--version"), "xcode": command("xcodebuild", "-version"),
              "runtime_lock_sha256": digest(Path(__file__).with_name("runtime.lock")),
              "artifacts": {p.name: {"sha256": digest(p), "bytes": p.stat().st_size}
                            for p in (image, Path(str(image) + ".cdx.json"), Path(str(image) + ".licenses.txt"))}}
    Path(str(image) + ".build.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        receipt(Path(sys.argv[1]))
    else:
        inventory(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:])
