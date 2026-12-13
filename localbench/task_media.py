"""Offline preconversion. Only an explicit CLI invocation starts a media decoder."""

import json
import os
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path


def _words(text):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return "".join(
        c if c.isalnum() or unicodedata.category(c).startswith("M") else " " for c in normalized
    ).split()


def valid_reference(ref):
    return isinstance(ref, str) and len(ref) <= 4096 and 0 < len("".join(_words(ref))) <= 4096


def _rate(a, b):
    # Myers bit-vector edit distance, with the short reference along the bit axis.
    masks = {}
    for i, unit in enumerate(a):
        masks[unit] = masks.get(unit, 0) | (1 << i)
    edits = len(a)
    top = 1 << (edits - 1)
    positive, negative = -1, 0
    for unit in b:
        eq = masks.get(unit, 0)
        vertical = eq | negative
        horizontal = (((eq & positive) + positive) ^ positive) | eq
        more = negative | ~(horizontal | positive)
        less = positive & horizontal
        edits += int(bool(more & top)) - int(bool(less & top))
        more = (more << 1) | 1
        positive = (less << 1) | ~(vertical | more)
        negative = more & vertical
    return edits / len(a)


def transcription(reference, actual):
    if not isinstance(actual, str) or len(actual) > 8192:
        return None
    a, b = _words(reference), _words(actual)
    return dict(wer=_rate(a, b), cer=_rate("".join(a), "".join(b)))


def _helper():
    override = os.environ.get("LOCALBENCH_MEDIA_HELPER")
    executable = Path(sys.executable).resolve()
    contents = executable.parent.parent.parent.parent
    packaged = executable.is_relative_to(contents / "Resources/runtime/bin")
    if not packaged and not override:
        raise ValueError("Build the macOS media helper or convert offline to PNG/JPEG files first")
    path = contents / "MacOS" / "localbench-media" if packaged else Path(override)
    if (
        sys.platform != "darwin"
        or not path.is_absolute()
        or path.is_symlink()
        or not path.is_file()
        or not os.access(path, os.X_OK)
    ):
        raise ValueError("Install the macOS media helper or convert offline to PNG/JPEG files first")
    return path


def _local(name):
    if not isinstance(name, (str, Path)) or not str(name) or ":" in str(name) or "\\" in str(name):
        raise ValueError("a local path is required")
    path = Path(name).expanduser()
    if ".." in path.parts or path.is_symlink() or str(path).startswith("//"):
        raise ValueError("use a local path without traversal or symlinks")
    return path.parent.resolve(strict=True) / path.name


def convert(source, *, out, prompt, expected, frames=4, page=1):
    """Produce an exact-match JSONL row plus bounded JPEGs in a newly created directory."""
    from .tasks import _custom, _read

    input_path = _local(source)
    destination = _local(out)
    suffix = input_path.suffix.lower()
    pdf = suffix == ".pdf"
    if (
        suffix not in (".pdf", ".mp4", ".mov")
        or type(frames) is not int
        or not 2 <= frames <= 4
        or type(page) is not int
        or not 1 <= page <= 10000
        or (not pdf and page != 1)
        or (pdf and frames != 4)
    ):
        raise ValueError("expected a PDF page (1–10000) or MP4/MOV clip (2–4 frames)")
    if destination.exists() or not all(
        isinstance(v, str) and v.strip() and len(v) <= 8192 for v in (prompt, expected)
    ):
        raise ValueError("specify a new output directory and short nonempty prompt and reference")
    if input_path.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("media input exceeds 128 MiB")
    raw = _read(input_path, 128 * 1024 * 1024)
    if (pdf and not raw.startswith(b"%PDF-")) or (not pdf and raw[4:8] != b"ftyp"):
        raise ValueError("expected PDF or self-contained MP4/MOV")
    helper = _helper()
    with tempfile.TemporaryDirectory(prefix="localbench-media-") as temp:
        root = Path(temp)
        src = root / ("source" + suffix)
        src.write_bytes(raw)
        try:
            subprocess.run(
                [str(helper), str(src), str(page if pdf else frames)],
                check=True,
                cwd=root,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=60,
                env={k: os.environ[k] for k in ("HOME", "TMPDIR", "LANG") if k in os.environ},
            )
        except (subprocess.SubprocessError, OSError):
            raise ValueError(
                "cannot convert media, check the page or supply a local clip up to 120 seconds"
            ) from None
        names = [f"view-{i}.jpg" for i in range(1 if pdf else frames)]
        case = {
            "prompt": prompt,
            "expected": expected,
            "image" if pdf else "frames": names[0] if pdf else names,
        }
        dataset = root / "dataset.jsonl"
        dataset.write_text(json.dumps(case, ensure_ascii=False) + "\n", encoding="utf8")
        _custom(dataset)
        destination.mkdir(mode=0o700)
        created = []
        try:
            for name in [*names, dataset.name]:
                with (destination / name).open("xb") as stream:
                    created.append(destination / name)
                    stream.write((root / name).read_bytes())
        except OSError:
            for path in created:
                path.unlink(missing_ok=True)
            destination.rmdir()
            raise
    return destination / "dataset.jsonl"
