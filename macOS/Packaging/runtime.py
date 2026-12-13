"""Stage a private Python distribution in a fresh app and audit its contents."""

import os
import shutil
import subprocess
import sys
import tomllib
from importlib import metadata
from pathlib import Path


def main():
    packaging = Path(__file__).resolve().parent
    root = packaging.parents[1]
    runtime = Path(sys.prefix).resolve()
    assert sys.version_info[:3] == (3, 12, 16)
    assert runtime == Path(sys.argv[1]).resolve() / "Contents/Resources/runtime"
    library = runtime / "lib/python3.12"
    site = library / "site-packages"
    shutil.copytree(root / "localbench", site / "localbench",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    with (root / "pyproject.toml").open("rb") as manifest:
        version = tomllib.load(manifest)["project"]["version"]
    import localbench
    assert Path(localbench.__file__).is_relative_to(site)
    assert localbench.__version__ == version
    # Exclude packaging tools and developer files, including scripts with
    # non-relocatable shebangs. Keep distribution metadata and license files.
    for folder in [runtime / "include", runtime / "share", runtime / "lib/pkgconfig",
                   library / "config-3.12-darwin", library / "test", library / "ensurepip",
                   site / "pip", *site.glob("pip-*.dist-info")]:
        if folder.is_dir():
            shutil.rmtree(folder)
    (runtime / "lib/libpython3.12.a").unlink(missing_ok=True)
    for entry in (runtime / "bin").iterdir():
        if entry.name not in {"python3.12", "python3", "python"}:
            entry.unlink()
    for cache in runtime.rglob("__pycache__"):
        shutil.rmtree(cache)
    licenses = runtime.parent / "licenses"
    shutil.copyfile(next(site.glob("transformers-*.dist-info/licenses/LICENSE")),
                    licenses / "Apache-2.0.txt")
    notices = [
        "llama.cpp b13171 · https://github.com/ggml-org/llama.cpp/tree/b13171 · see llama/LICENSE",
        "CPython 3.12.16 and linked libraries: python-build-standalone 20261211.",
        "See licenses/ and PYTHON.json for license texts and build information.",
        "Python packages retain their licenses and metadata in runtime/lib/python3.12/site-packages.",
        "The Apache-2.0.txt license also covers kernels, sentencepiece and tokenizers.",
        "tqdm sources: https://github.com/tqdm/tqdm and the bundled tqdm directory.",
        "", "Bundled distributions (unmodified Python sources):",
    ]
    locked = dict(line.split()[0].split("==") for line in
                  (packaging / "runtime.lock").read_text().splitlines() if line[:1].isalpha())
    for package, pinned in sorted(locked.items()):
        assert metadata.version(package) == pinned, package
        notices.append(f"{package} {pinned}   https://pypi.org/project/{package}/{pinned}/")
    (runtime.parent / "Third-Party Notices.txt").write_text("\n".join(notices) + "\n")
    # Sign native extensions inside-out. Skip data, including the MLX Metal library.
    for path in runtime.rglob("*"):
        if path.is_symlink():
            if path.readlink().is_absolute() or not path.resolve(strict=True).is_relative_to(runtime):
                raise ValueError(f"Non-relocatable link: {path}")
        elif path.suffix in {".so", ".dylib"} or path == runtime / "bin/python3.12":
            signer = os.getenv("LB_CODESIGN", "-")
            flags = ["--timestamp=none"] if signer == "-" else ["--timestamp", "--options", "runtime"]
            subprocess.run(["codesign", "-f", "-s", signer, *flags, str(path)], check=True)


if __name__ == "__main__":
    main()
