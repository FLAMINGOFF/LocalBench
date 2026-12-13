"""Specialist benchmarks, validated local datasets and bounded tool transcripts.

No generated code is evaluated here. A tool is a finite table of allowed
requests and deterministic replies, not a bridge to services on the host.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import math
import os
import random
import re
import stat
import struct
import zlib
from decimal import Decimal, InvalidOperation
from itertools import islice
from pathlib import Path

from . import task_audit, task_banks, task_imports, task_media, task_quality
from .suites import equal_result
from .task_banks import BANK_SIZES
from .task_imports import FORMATS

SUITES = (
    "math",
    "logic",
    "code",
    "long",
    "vision",
    "tools",
    "agent",
    "custom",
    "hallucination",
    "instruction",
    "structured",
    "memory",
) + task_banks.EXTRA
_DEFAULTS = dict(zip(SUITES, (8, 8, 8, 4, 4, 4, 3, None, 8, 8, 8, 6)))
_DEFAULTS.update(dict.fromkeys(task_banks.EXTRA, 6))
VERSION = "2"
_MIB = 1024 * 1024
_MAX_IMAGE = 4 * _MIB
_MAX_LINE = 64 * 1024
_PNG = b"\x89PNG\r\n\x1a\n"


def audit(
    suite, *, seed=42, context=8192, dataset=None, format=None, limit=0, language="all", difficulty="all"
):
    cases = iter_cases(
        suite,
        seed=seed,
        context=context,
        dataset=dataset,
        format=format,
        limit=limit,
        language=language,
        difficulty=difficulty,
    )
    return dict(suite=suite, version=VERSION, **task_audit.inspect_cases(cases))


def calibrate(reports):
    return task_audit.calibrate(reports)


def convert_media(source, *, out, prompt, expected, frames=4, page=1):
    """Explicitly convert a local file to a custom dataset before running the benchmark."""
    return task_media.convert(source, out=out, prompt=prompt, expected=expected, frames=frames, page=page)


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _parse(text):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate JSON key")
        return obj

    if not isinstance(text, str) or len(text) > _MAX_LINE:
        raise ValueError("invalid JSON length")
    data = json.loads(text, object_pairs_hook=unique)
    _json(data).encode("utf8")  # Also reject non-finite numbers and invalid Unicode.
    return data


def _read(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError("a local regular file is required")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("regular files only")
        payload = stream.read(limit + 1)
    if not 0 < len(payload) <= limit:
        raise ValueError("file is empty or exceeds size limit")
    return payload


def _dimensions(width, height):
    if not (1 <= width <= 4096 and 1 <= height <= 4096):
        raise ValueError("invalid image size")


def _png_check(data):
    if not data.startswith(_PNG) or data[8:16] != b"\x00\x00\x00\rIHDR":
        raise ValueError("invalid PNG header")
    _dimensions(*struct.unpack_from(">II", data, 16))
    index, pixels = 8, False
    while index + 12 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, index)
        end = index + 12 + size
        if (
            end > len(data)
            or zlib.crc32(data[index + 4 : end - 4]) != struct.unpack_from(">I", data, end - 4)[0]
            or kind == b"acTL"
            or (kind == b"IHDR" and index != 8)
        ):
            raise ValueError("corrupt or animated PNG")
        pixels |= kind == b"IDAT" and size > 0
        if kind == b"IEND" and size == 0 and end == len(data) and pixels:
            return
        index = end
    raise ValueError("incomplete PNG")


def _jpeg_check(data):
    if data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"):
        index, frame = 2, False
        while index + 4 < len(data) and data[index] == 255:
            marker, size = struct.unpack_from(">BH", data, index + 1)
            if size < 2 or index + size + 2 >= len(data):
                break
            if marker in (0xC0, 0xC1, 0xC2):
                if size < 8:
                    break
                _dimensions(*struct.unpack_from(">HH", data, index + 5))
                frame = True
            if marker == 0xDA:
                if frame:
                    return
                break
            index += size + 2
    raise ValueError("invalid JPEG")


def _data_url(mime, payload):
    return f"data:image/{mime};base64," + base64.b64encode(payload).decode("ascii")


def _image(root, name):
    if (
        not isinstance(name, str)
        or not name
        or "\\" in name
        or ":" in name
        or Path(name).is_absolute()
        or ".." in Path(name).parts
    ):
        raise ValueError("image paths must be relative to the dataset")
    path = root
    for part in Path(name).parts:
        path /= part
        if path.is_symlink():
            raise ValueError("image symlinks are not allowed")
    if not path.resolve().is_relative_to(root):
        raise ValueError("image outside dataset")
    ext = path.suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg"}:
        raise ValueError("expected a PNG or JPEG")
    data = _read(path, _MAX_IMAGE)
    if ext == ".png":
        _png_check(data)
        return _data_url("png", data), len(data)
    _jpeg_check(data)
    return _data_url("jpeg", data), len(data)


def _strings(values):
    return (
        isinstance(values, list)
        and 1 <= len(values) <= 64
        and all(isinstance(v, str) and v.strip() for v in values)
    )


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _custom(dataset):
    if not dataset:
        raise ValueError("custom requires a local .jsonl dataset")
    path = Path(dataset).expanduser()
    if path.suffix.lower() != ".jsonl":
        raise ValueError("expected a .jsonl file")
    root = path.parent.resolve()
    data = _read(path, 4 * _MIB)
    cases, seen, image_bytes = [], set(), 0
    allowed = {
        "id",
        "prompt",
        "expected",
        "answer",
        "rubric",
        "tolerance",
        "image",
        "images",
        "language",
        "difficulty",
        "audio",
        "frames",
        "history",
        "followups",
        "pair",
        "family",
        "source_type",
        "explanation",
        "workspace",
    }
    for line, raw in enumerate(data.splitlines(), 1):
        if not raw.strip():
            continue
        try:
            if len(cases) >= 256 or len(raw) > _MAX_LINE:
                raise ValueError
            row = _parse(raw.decode("utf8"))
            if (
                not isinstance(row, dict)
                or row.keys() - allowed
                or ("expected" in row and "answer" in row)
                or ("expected" not in row and "answer" not in row and row.get("rubric") != "unscored")
                or ("image" in row and "images" in row)
            ):
                raise ValueError
            key = row.get("id", f"custom-{len(cases) + 1:03d}")
            if not isinstance(key, str) or not re.fullmatch(r"[\w-][\w.-]{0,63}", key) or key in seen:
                raise ValueError
            seen.add(key)
            prompt = row.get("prompt")
            if not isinstance(prompt, str) or not prompt.strip():
                raise ValueError
            kind = row.get("rubric", "exact")
            expected = row.get("expected", row.get("answer"))
            tolerance = row.get("tolerance", 0)
            if kind == "contains" and isinstance(expected, str):
                expected = [expected]
            if (
                kind
                not in (
                    "exact",
                    "contains",
                    "any_of",
                    "json",
                    "number",
                    "local_judge",
                    "transcript",
                    "unscored",
                    "workspace",
                )
                or (kind == "unscored" and expected not in (None, ""))
                or kind == "transcript"
                and ("audio" not in row or not task_media.valid_reference(expected))
                or kind == "local_judge"
                and not (isinstance(expected, str) and expected.strip())
                or (kind == "exact" and not (isinstance(expected, str) and expected.strip()))
                or (kind in ("contains", "any_of") and not _strings(expected))
                or (kind == "number" and not (_number(expected) and _number(tolerance) and tolerance >= 0))
                or (kind != "number" and "tolerance" in row)
            ):
                raise ValueError
            if kind == "exact":
                expected = expected.strip()
            if kind == "any_of":
                expected = [value.strip() for value in expected]
            case = dict(id=key, prompt=prompt, expected=expected, rubric=kind, tolerance=tolerance)
            for attr, choices in (
                ("language", ("en", "zh", "ja", "ko")),
                ("difficulty", ("easy", "medium", "hard")),
            ):
                if attr in row:
                    if row[attr] not in choices:
                        raise ValueError
                    case[attr] = row[attr]
            if "explanation" in row:
                note = row["explanation"]
                if not isinstance(note, str) or not note.strip() or len(note) > 4096:
                    raise ValueError
                case["explanation"] = note
            if kind == "workspace" or "workspace" in row:
                if kind != "workspace" or any(
                    k in row for k in ("history", "audio", "image", "images", "frames")
                ):
                    raise ValueError
                from .task_workspace import prepare

                prepare(case, row["workspace"], _function)
            if "source_type" in row:
                if row["source_type"] not in ("authored", "generated", "user_reviewed", "imported"):
                    raise ValueError
                case["source_type"] = row["source_type"]
            for attr in ("pair", "family"):
                if attr in row:
                    if not isinstance(row[attr], str) or not re.fullmatch(
                        r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,63}", row[attr]
                    ):
                        raise ValueError
                    case[attr] = row[attr]
            if "followups" in row:
                turns = row["followups"]
                if (
                    not _strings(turns)
                    or len(turns) > 8
                    or kind not in ("exact", "contains", "any_of", "json", "number")
                    or any(k in row for k in ("audio", "image", "images", "frames", "history"))
                ):
                    raise ValueError
                case["turns"] = turns
            if "history" in row:
                history = row["history"]
                if not isinstance(history, list) or len(history) % 2 or not 2 <= len(history) <= 16:
                    raise ValueError
                for i, msg in enumerate(history):
                    if (
                        not isinstance(msg, dict)
                        or set(msg) != {"role", "content"}
                        or msg["role"] != ("user", "assistant")[i % 2]
                        or not isinstance(msg["content"], str)
                        or not msg["content"].strip()
                    ):
                        raise ValueError
                case["history"] = history
            if sum(key in row for key in ("audio", "frames", "image", "images")) > 1:
                raise ValueError
            if "audio" in row:
                import io
                import wave

                name = row["audio"]
                if (
                    not isinstance(name, str)
                    or not name.lower().endswith(".wav")
                    or ".." in Path(name).parts
                    or Path(name).is_absolute()
                    or ":" in name
                    or "\\" in name
                ):
                    raise ValueError
                wav = root
                for part in Path(name).parts:
                    wav /= part
                    if wav.is_symlink():
                        raise ValueError
                if not wav.resolve().is_relative_to(root):
                    raise ValueError
                raw_audio = _read(wav, _MAX_IMAGE)
                try:
                    with wave.open(io.BytesIO(raw_audio), "rb") as sound:
                        if not 0 < sound.getnframes() <= 60 * sound.getframerate():
                            raise ValueError
                        if sound.getnchannels() not in (1, 2) or sound.getsampwidth() != 2:
                            raise ValueError
                        if (
                            len(sound.readframes(sound.getnframes()))
                            != sound.getnframes() * 2 * sound.getnchannels()
                        ):
                            raise ValueError
                except (EOFError, wave.Error):
                    raise ValueError from None
                image_bytes += len(raw_audio)
                if image_bytes > 16 * _MIB:
                    raise ValueError
                case["audio"] = base64.b64encode(raw_audio).decode("ascii")
            if "frames" in row:
                if not isinstance(row["frames"], list) or len(row["frames"]) < 2:
                    raise ValueError
                row["images"] = row["frames"]
                case["frame_count"] = len(row["images"])
            if "images" in row or "image" in row:
                paths = row.get("images", [row.get("image")])
                if not _strings(paths) or len(paths) > 4:
                    raise ValueError
                case["images"] = []
                for name in paths:
                    url, size = _image(root, name)
                    image_bytes += size
                    if image_bytes > 16 * _MIB:
                        raise ValueError
                    case["images"].append(url)
            cases.append(case)
        except (ValueError, TypeError, OSError, RecursionError, OverflowError, struct.error):
            # A filename, question, answer or parser excerpt could be sensitive.
            raise ValueError(f"invalid custom dataset at line {line}") from None
    if not cases:
        raise ValueError("no cases in dataset")
    return cases


def _long(rng, context, count, language, difficulty):
    """Correlate tables across distant paragraphs, avoiding repeated fillers."""
    if type(context) is not int or not 1024 <= context <= 262144:
        raise ValueError("long context must be 1024..262144")
    budget = context - 256
    for position in range(BANK_SIZES["long"]):
        lang = "zh" if position % 2 == 0 else "en"
        index = (0, 2, 1, 3, 4, 5, 6, 7)[position // 2 % 8]
        level = ("easy", "medium", "hard", "hard", "medium", "medium", "hard", "hard")[index]
        if not position % 2:
            state = rng.getstate()
        else:
            rng.setstate(state)
        salt = f"{rng.getrandbits(64):016x}"
        prefix = f"Ledger {salt}. Independent records marked by type.\n"
        keys = [f"{x:06X}" for x in rng.sample(range(0x1000000), 12)]
        quantities = rng.sample(range(30, 100), 5)
        if index < 2:
            num = 3 if index == 0 else 5
            needles = [f"bin {key} count {q}\n" for key, q in zip(keys, quantities)][:num]
            order = rng.sample(range(num), num)
            targets = ", ".join(keys[i] for i in order)
            suffix = f"Report counts for bins {targets}, in this order. Only a JSON array of integers."
            answer = [quantities[i] for i in order]
            kind = "json"
        elif index == 2:
            needles = [
                f"crate {keys[1]} route {keys[2]}\n",
                f"route {keys[2]} depot {keys[3]}\n",
                f"order {keys[0]} crate {keys[1]}\n",
            ]
            suffix = f"Follow order {keys[0]} through its crate and route. Only return the depot ID."
            answer, kind = keys[3], "exact"
        elif index < 7 and index > 3:
            needles = [f"bin {key} count {q}\n" for key, q in zip(keys, quantities)]
            targets = ", ".join(keys[:5])
            if index == 4:
                suffix = f"Which of bins {targets} has the largest count? Return only its ID."
                answer, kind = keys[quantities.index(max(quantities))], "exact"
            elif index == 5:
                suffix = f"Total the counts of bins {targets}. Only an integer."
                answer, kind = sum(quantities), "number"
            else:
                suffix = f"List bins {targets} from smallest count to largest. Only a JSON array of bin IDs."
                answer = [item for _, item in sorted(zip(quantities, keys))]
                kind = "json"
        else:
            sold, rate = rng.randint(5, 25), rng.randint(2, 12)
            needles = [
                f"order {keys[0]} crate {keys[1]}\n",
                f"crate {keys[1]} bin {keys[2]}\n",
                f"bin {keys[2]} count {quantities[0]}\n",
                f"crate {keys[1]} sold {sold} unit_price {rate}\n",
            ]
            suffix = (
                f"For order {keys[0]}, subtract the crate's sold units from its bin count. "
                "Multiply the remaining units by its unit_price. Only return an integer."
            )
            answer, kind = (quantities[0] - sold) * rate, "number"

        if index == 7:
            suffix = (
                f"Follow order {keys[0]} to its crate and bin. "
                "Return a JSON array [original count, sold, total revenue on units sold]."
            )
            answer, kind = [quantities[0], sold, sold * rate], "json"
            needles.reverse()
        if language not in ("all", lang) or difficulty not in ("all", level):
            continue
        if lang == "zh":
            prefix = f"库存台账 {salt}。bin 是货位，crate 是箱，route 是路线，count 是库存。\n"
            suffix = (
                f"按顺序给出货位 {targets} 的库存数量，只输出整数 JSON 数组。"
                if index < 2
                else f"从订单 {keys[0]} 查找对应的箱号和路线，只写最终的 depot 编号。"
                if index == 2
                else f"查订单 {keys[0]} 的箱及其货位，用库存减去已售件数再乘单价。只写整数。"
                if index == 3
                else f"货位 {targets} 中哪一个库存最多？只写编号。"
                if index == 4
                else f"求货位 {targets} 的总库存，只写整数。"
                if index == 5
                else f"将货位 {targets} 按库存升序排列。只写编号组成的 JSON 数组。"
                if index == 6
                else f"查订单 {keys[0]} 的箱及其货位，输出 JSON 数组 [原库存, 已售件数, 已售总收入]。"
            )
        rows = []

        def document(n):
            while len(rows) < n:
                raw = hashlib.sha256(f"{salt}/{len(rows)}".encode()).hexdigest().upper()
                while raw[:6] in keys or raw[6:12] in keys:
                    raw = hashlib.sha256(raw.encode()).hexdigest().upper()
                number = int(raw[12:16], 16)
                rows.append(
                    (
                        f"crate {raw[:6]} route {raw[6:12]}\n",
                        f"order {raw[:6]} crate {raw[6:12]}\n",
                        f"route {raw[:6]} depot {raw[6:12]}\n",
                        f"bin {raw[:6]} count {number % 90 + 10}\n",
                        f"crate {raw[:6]} sold {number % 20 + 1} unit_price {number % 11 + 2}\n",
                        f"crate {raw[:6]} bin {raw[6:12]}\n",
                    )[number % 6]
                )
            body = rows[:n]
            for i, needle in enumerate(needles):
                slot = round(n * (0.08 + 0.84 * i / (len(needles) - 1)))
                body.insert(slot + i, needle)
            return prefix + "".join(body) + suffix

        # Reserve 256 for completion. With no tokenizer, fit by UTF-8 bytes and
        # explicitly withhold a claim that the requested tier was verified.
        n = max(8, budget // 26)
        padding = ""
        best = None
        for _ in range(12):
            text = document(n).replace(salt, salt + padding, 1)
            try:
                tokens = count(text) if count is not None else None
            except NotImplementedError:
                tokens = None
            if tokens is not None and (type(tokens) is not int or tokens <= 0):
                raise ValueError("invalid input token count")
            size = tokens if tokens is not None else len(text.encode("utf8"))
            if size <= budget and (best is None or size > best[0]):
                best = (size, text, tokens)
            if 98 * budget <= size * 100 <= 100 * budget:
                break
            # A whole row can exceed 2% of the smallest window. Fit the
            # remaining few tokens by extending the document identifier.
            if 0 < budget - size < 48:
                padding += salt[: max(1, min(16, budget - size - 1))]
                continue
            adjusted = min(budget // 3, max(1, round(n * 0.99 * budget / size)))
            if adjusted == n and size > budget:
                adjusted = max(1, n - 1)
            if n == adjusted:
                break
            n = adjusted
        if best is None:
            raise ValueError("context cannot fit long task with output reserve")
        yield dict(
            prompt=best[1],
            expected=answer,
            rubric=kind,
            context=context,
            input_tokens=best[2],
            group="retrieval" if index < 2 else "reasoning",
            id=f"long-{position + 1:02}",
            language=lang,
            difficulty=level,
            pair=f"long-{position // 2 + 1:04d}",
            family=f"long-{index + 1}",
        )


def _chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def _png(shapes):
    """Small RGB fixtures synthesized directly from geometry, with no text metadata."""
    size = 384
    colors = {
        "red": b"\xe2\x26\x3d",
        "blue": b"\x1a\x56\xd0",
        "green": b"\x12\x9a\x52",
        "orange": b"\xff\x95\x09",
    }
    pixels = [bytearray(b"\xff" * size * 3) for _ in range(size)]
    for color, x, y, width, height, circle in shapes:
        for dy in range(height):
            inset = 0
            if circle:
                radius = width / 2
                inset = round(radius - math.sqrt(radius**2 - (dy + 0.5 - radius) ** 2))
            pixels[y + dy][3 * (x + inset) : 3 * (x + width - inset)] = colors[color] * (width - 2 * inset)
    raw = b"".join(b"\0" + row for row in pixels)
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return _data_url(
        "png", _PNG + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")
    )


def _function(name, description, /, **params):
    schema = {
        "type": "object",
        "properties": {k: {"type": v} for k, v in params.items()},
        "required": list(params),
        "additionalProperties": False,
    }
    return {"type": "function", "function": {"name": name, "description": description, "parameters": schema}}


def _bank(suite, rng, context, count, language, difficulty):
    if suite == "long":
        yield from _long(rng, context, count, language, difficulty)
    else:
        yield from task_banks.generated(suite, rng, _png, _function)


def _metadata(case, suite, number):
    # Difficulty is a structural planning label, not an empirical model score.
    language = "zh" if re.search(r"[\u3400-\u9fff]", case["prompt"]) else "en"
    case.setdefault("language", language)
    case.setdefault("difficulty", "unknown")
    case.setdefault(
        "source_type",
        "imported" if suite == "custom" else "authored" if suite == "bilingual" else "generated",
    )
    case.setdefault("difficulty_basis", "supplied" if suite == "custom" else "design")
    case.setdefault("family", case.get("format", suite))
    case.setdefault("protocol", f"localbench/{case.get('format', suite)}/v{VERSION}")


def count_cases(suite, *, seed=42, context=8192, limit=None, language="all", difficulty="all"):
    if suite not in BANK_SIZES:
        raise ValueError("expected a built-in suite")
    size = _DEFAULTS[suite] if limit is None else min(limit or BANK_SIZES[suite], BANK_SIZES[suite])
    if language in ("ja", "ko"):
        return 0
    if language == difficulty == "all":
        return size
    if suite == "long":
        levels = ("easy", "hard", "medium", "hard", "medium", "medium", "hard", "hard")
        return min(
            size,
            sum(
                difficulty in ("all", levels[i // 2 % 8]) and language in ("all", ("zh", "en")[i % 2])
                for i in range(BANK_SIZES[suite])
            ),
        )
    if suite == "english" and language == "zh":
        return 0
    if difficulty == "all":
        return min(size, BANK_SIZES[suite] if suite == "english" else BANK_SIZES[suite] // 2)
    return sum(
        1
        for _ in iter_cases(
            suite, seed=seed, context=context, limit=limit, language=language, difficulty=difficulty
        )
    )


def case_count(suite, *, limit=None, task_language="all", difficulty="all", seed=42, context=8192):
    return count_cases(
        suite, limit=limit, language=task_language, difficulty=difficulty, seed=seed, context=context
    )


def iter_cases(
    suite,
    *,
    seed=42,
    context=8192,
    dataset=None,
    count=None,
    limit=None,
    format=None,
    language="all",
    difficulty="all",
):
    """Yield stable prefixes, keeping only a single long document and row digests."""
    if language not in ("all", "zh", "en", "ja", "ko") or difficulty not in ("all", "easy", "medium", "hard"):
        raise ValueError("unknown language or difficulty")
    if suite not in SUITES or (limit is not None and (type(limit) is not int or limit < 0)):
        raise ValueError("unknown suite or invalid case limit")
    if suite != "custom" and language in ("ja", "ko"):
        return
    if suite == "custom":
        fmt = (format or "jsonl").lower()
        if fmt not in FORMATS:
            raise ValueError("unknown dataset format")
        cases = (
            _custom(dataset)
            if fmt == "jsonl"
            else task_imports.load(dataset, fmt, _image, _png_check, _jpeg_check)
        )
        yield_from = cases
        size = limit or None
    else:
        rng = random.Random(f"LocalBench-{VERSION}/{suite}/{seed}")
        size = _DEFAULTS[suite] if limit is None else min(limit or BANK_SIZES[suite], BANK_SIZES[suite])
        yield_from = islice(_bank(suite, rng, context, count, language, difficulty), BANK_SIZES[suite])
    chosen = 0
    for i, case in enumerate(yield_from, 1):
        _metadata(case, suite, i)
        if language not in ("all", case["language"]) or difficulty not in ("all", case["difficulty"]):
            continue
        case.setdefault("id", f"{suite}-{i:02}")
        case.update(suite=suite, version=VERSION)
        if "tools" in case:
            case["tools"] = copy.deepcopy(case["tools"])
        if "steps" in case:
            case["steps"] = copy.deepcopy(case["steps"])
        case["digest"] = hashlib.sha256(_json(case).encode()).hexdigest()
        yield case
        chosen += 1
        if chosen == size:
            break


def build(
    suite,
    *,
    seed=42,
    context=8192,
    dataset=None,
    count=None,
    limit=None,
    format=None,
    language="all",
    difficulty="all",
):
    """Materialize a small sample or a full bank. Use iter_cases for large inputs."""
    return list(
        iter_cases(
            suite,
            seed=seed,
            context=context,
            dataset=dataset,
            count=count,
            limit=limit,
            format=format,
            language=language,
            difficulty=difficulty,
        )
    )


class Dataset:
    """Freeze a selected prefix by digest, then verify each row before dispatch."""

    def __init__(self, dataset, format=None, limit=None, language="all", difficulty="all"):
        self._options = dict(
            dataset=dataset, format=format, limit=limit, language=language, difficulty=difficulty
        )
        self.has_images = False
        self.has_audio = False
        self.has_history = False
        self.has_tools = False
        digests = []
        for row in iter_cases("custom", **self._options):
            self.has_history |= bool(row.get("history") or row.get("turns"))
            self.has_audio |= bool(row.get("audio"))
            self.has_images |= bool(row.get("images"))
            self.has_tools |= bool(row.get("tools"))
            digests.append(row["digest"])
        self.digests = tuple(digests)

    def __len__(self):
        return len(self.digests)

    def __iter__(self):
        size = 0
        for row in iter_cases("custom", **self._options):
            if size >= len(self) or row["digest"] != self.digests[size]:
                raise ValueError("dataset changed after validation")
            size += 1
            yield row
        if size != len(self):
            raise ValueError("dataset changed after validation")


def _same_shape(obj, reference):
    if type(obj) is not type(reference):
        return False
    if isinstance(obj, dict):
        return obj.keys() == reference.keys() and all(_same_shape(obj[k], v) for k, v in reference.items())
    if isinstance(obj, list):
        return len(obj) == len(reference) and all(_same_shape(a, b) for a, b in zip(obj, reference))
    return True


def _score(case, text):
    kind, expected = case["rubric"], case["expected"]
    if not isinstance(text, str) or not text.strip():
        return False, "empty_answer"
    value = text.strip()
    if kind == "json":
        try:
            ok = equal_result(_parse(value), expected)
        except (ValueError, RecursionError, OverflowError):
            return False, "invalid_json"
    elif kind == "number":
        if not re.fullmatch(r"[+-]?[0-9]{1,128}(?:\.[0-9]{1,128})?(?:[eE][+-]?[0-9]{1,3})?", value):
            return False, "invalid_number"
        try:
            ok = abs(Decimal(value) - Decimal(str(expected))) <= Decimal(str(case.get("tolerance", 0)))
        except InvalidOperation:
            return False, "invalid_number"
    elif kind in ("math_answer", "ocr", "qa", "ruler"):
        ok = task_imports.matches(kind, value, expected)
    elif kind == "contains":
        ok = all(part in value for part in expected)
    elif kind == "any_of":
        ok = value in expected
    else:
        ok = value == expected
    return ok, "ok" if ok else "wrong_answer"


def _tool_call(reply, step, used):
    calls = reply.get("tool_calls")
    if not isinstance(calls, list) or len(calls) != 1:
        return None, "expected_one_tool_call"
    call = calls[0]
    if not isinstance(call, dict) or call.get("type", "function") != "function":
        return None, "invalid_tool_call"
    tool = call.get("function")
    if not isinstance(tool, dict) or tool.get("name") != step[0]:
        return None, "wrong_tool"
    identifier = call.get("id") or f"call_{len(used) + 1}"
    if not isinstance(identifier, str) or len(identifier) > 256 or identifier in used:
        return None, "invalid_call_id"
    args = tool.get("arguments")
    try:
        if isinstance(args, str):
            args = _parse(args)
        if not equal_result(args, step[1]):
            return None, "wrong_arguments"
    except (ValueError, RecursionError, OverflowError):
        return None, "invalid_arguments"
    used.add(identifier)
    return dict(id=identifier, type="function", function=dict(name=step[0], arguments=_json(args))), "ok"


def _evaluate(case, chat, max_tokens, seed, synthetic):
    if case["rubric"] == "workspace":
        from . import task_workspace

        return task_workspace.evaluate(case, chat, max_tokens, seed, synthetic, _parse)
    content = case["prompt"]
    if case.get("images"):
        content = [{"type": "text", "text": content}] + [
            {"type": "image_url", "image_url": {"url": image}} for image in case["images"]
        ]
    if case.get("audio"):
        content = [
            dict(type="text", text=content),
            dict(type="input_audio", input_audio=dict(format="wav", data=case["audio"])),
        ]
    messages = list(case.get("history", [])) + [{"role": "user", "content": content}]
    if case["rubric"] in ("ranking", "sts"):
        return task_quality.vector(case, chat, synthetic)
    calls, used = [], set()
    steps = case.get("steps", [])
    details = dict(
        rubric=case["rubric"],
        required_tools=len(steps),
        matched_tools=0,
        language=case["language"],
        difficulty=case["difficulty"],
    )

    def result(ok, reason, *, unknown=False):
        return dict(
            passed=ok and not unknown,
            reason=reason,
            calls=calls,
            details=details,
            status="unverified" if unknown else ("pass" if ok else "fail"),
            synthetic=synthetic,
        )

    followups = case.get("turns", [])
    for turn in range(len(steps) + len(followups) + 1):
        reply = chat(
            copy.deepcopy(messages), max_tokens=max_tokens, seed=seed, tools=copy.deepcopy(case.get("tools"))
        )
        if not isinstance(reply, dict):
            raise ValueError("invalid chat response")
        calls.append(reply)
        if case["rubric"] == "unscored":
            return result(False, "workload_only", unknown=True)
        if reply.get("text") is not None and not isinstance(reply["text"], str):
            return result(False, "invalid_text")
        if reply.get("finish_reason") in ("length", "max_tokens", "limit"):
            return result(False, "output_limit")
        if turn < len(followups):
            if reply.get("tool_calls"):
                return result(False, "unexpected_tool_call")
            messages.extend(
                [
                    dict(role="assistant", content=reply.get("text") or ""),
                    dict(role="user", content=followups[turn]),
                ]
            )
            details["memory_turns"] = len(calls)
            continue
        if case["rubric"] == "bfcl":
            ok = task_imports.match_calls(case, reply.get("tool_calls") or [], _parse)
            return result(ok, "ok" if ok else "wrong_tool_calls")
        if case["rubric"] == "local_judge":
            return result(False, "local_judge_required", unknown=True)
        if case["rubric"] == "harness_only":
            return result(False, "external_harness_required", unknown=True)
        if case["rubric"] == "python_tests":
            return result(False, "code_judge_required", unknown=True)
        if turn < len(steps):
            step = steps[turn]
            clean, reason = _tool_call(reply, step, used)
            if clean is None:
                return result(False, reason)
            details["matched_tools"] += 1
            if case["rubric"] == "call":
                if (reply.get("text") or "").strip():
                    return result(False, "unexpected_prose")
                return result(True, "ok")
            messages.extend(
                [
                    {"role": "assistant", "content": reply.get("text") or "", "tool_calls": [clean]},
                    {"role": "tool", "tool_call_id": clean["id"], "content": _json(step[2])},
                ]
            )
            continue

        if reply.get("tool_calls"):
            return result(False, "unexpected_tool_call")
        if case["rubric"] == "transcript":
            rates = task_media.transcription(case["expected"], reply.get("text") or "")
            if rates is None:
                return result(False, "transcript_too_long")
            details.update(rates)
            ok = rates["wer"] == 0
            return result(ok, "ok" if ok else "transcript_mismatch")
        if case["rubric"] in ("anls", "patch", "ifeval", "rag"):
            ok, reason, meta = task_quality.special(case, reply.get("text") or "", _parse)
            details.update(meta)
            return result(bool(ok), reason, unknown=ok is None)
        ok, reason = _score(case, reply.get("text"))
        if case["suite"] == "hallucination":
            value = (reply.get("text") or "").strip()
            details.update(
                answerable=case["answerable"],
                abstained=value == "UNKNOWN",
                hallucinated=bool(value) and value != "UNKNOWN" and not ok,
            )
        elif case["suite"] == "structured":
            details.update(valid_json=False, schema_valid=False)
            try:
                obj = _parse(reply.get("text"))
                details.update(valid_json=True, schema_valid=_same_shape(obj, case["expected"]))
            except (ValueError, RecursionError, OverflowError):
                pass
        if case["suite"] == "long":
            total = case.get("input_tokens")
            reported = reply.get("prompt_tokens")
            budget = case["context"] - 256
            details.update(
                answer_passed=ok,
                input_tokens=total,
                reported_tokens=reported,
                context=case["context"],
                group=case["group"],
            )
            if not synthetic and (
                type(total) is not int
                or type(reported) is not int
                or reported != total
                or not 98 * budget <= 100 * total <= 100 * budget
                or reply.get("truncated") is not False
                or reply.get("context", case["context"]) != case["context"]
            ):
                return result(False, "length_unverified", unknown=True)
        return result(ok, reason)


def evaluate(case, chat, *, max_tokens=128, seed=42, judge_chat=None):
    """Score one case. Return raw responses in memory, never persist them here."""
    if "probe" in case:
        return task_quality.pair(case, chat, max_tokens, seed, False, _evaluate)
    result = _evaluate(case, chat, max_tokens, seed, synthetic=False)
    return task_quality.review(case, result, judge_chat, seed, _parse)


def demo(case):
    """Exercise the same scoring code with a labelled, zero-duration transcript."""
    steps = case.get("steps", [])
    replies = [("OK", []) for _ in case.get("turns", [])]
    for index, (name, args, _) in enumerate(steps, 1):
        fn = {"name": name, "arguments": _json(args)}
        replies.append(("", [dict(id=f"call_{index}", type="function", function=fn)]))
    kind, expected = case["rubric"], case["expected"]
    if kind == "bfcl":
        replies.append(("", task_imports.example_calls(case)))
    elif kind != "call":
        if kind == "unscored":
            text = ""
        elif kind in ("contains", "ruler"):
            text = " ".join(expected)
        elif kind in ("any_of", "ocr", "qa", "anls"):
            text = expected[0]
        elif kind in ("json", "rag"):
            text = _json(expected)
        else:
            text = str(expected)
        replies.append((text, []))

    def simulate(messages, **kwargs):
        text, calls = replies.pop(0)
        return dict(
            text=text,
            tool_calls=calls,
            synthetic=True,
            total_s=0.0,
            ttft_s=None,
            prompt_tokens=None,
            completion_tokens=None,
            generation_tps=None,
            finish_reason="tool_calls" if calls else "stop",
        )

    if "probe" in case:
        replies.append((str(case["probe"]["expected"]), []))
        return task_quality.pair(case, simulate, 128, 42, True, _evaluate)
    return _evaluate(case, simulate, 128, 42, synthetic=True)


def judge_code(case, text, image, register):
    """Second phase for supported HumanEval/MBPP tests, after releasing all models."""
    from . import judge

    if case.get("rubric") != "python_tests" or case.get("format") not in (
        "humaneval",
        "mbpp",
        "evalplus",
        "humaneval-plus",
        "mbpp-plus",
        "livecodebench",
        "coding",
    ):
        raise ValueError("expected a supported Python test case")
    if "inputs" in case:
        outcome = judge.grade_examples(case, text, image, register)
    else:
        outcome = judge.grade_assertions(
            case["entry"],
            case["tests"],
            case["format"] == "humaneval" or case.get("human", False),
            text,
            image,
            register,
        )
    status = "unverified" if outcome["status"] == "incomplete" else outcome["status"]
    return dict(
        status=status,
        passed=status == "pass",
        reason=outcome["reason"],
        details=dict(
            rubric="python_tests",
            tests=outcome.get("tests"),
            failed=outcome.get("cases", []),
            language=case["language"],
            difficulty=case["difficulty"],
        ),
        released=outcome["released"],
    )
