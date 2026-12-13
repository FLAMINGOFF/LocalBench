"""Offline benchmark data adapters. Neither records nor tests are plug-ins."""

import base64
import csv
import json
import os
import re
import stat
from fractions import Fraction
from pathlib import Path

from .suites import equal_result
from .task_formats import convert

FORMATS = (
    "jsonl",
    "rag",
    "mmlu-pro",
    "c-eval",
    "cmmlu",
    "gsm8k",
    "math-500",
    "humaneval",
    "mbpp",
    "longbench",
    "ruler",
    "bfcl",
    "mmbench",
    "ocrbench",
    "gpqa-diamond",
    "bbh",
    "arc",
    "hellaswag",
    "aime",
    "imo",
    "olympiadbench",
    "evalplus",
    "humaneval-plus",
    "mbpp-plus",
    "livecodebench",
    "swe-bench-verified",
    "ifeval",
    "longbench-v2",
    "infinitebench",
    "mmmu",
    "mathvista",
    "docvqa",
    "mteb",
    "beir",
    "truthfulqa",
    "halueval",
)
_MIB = 1 << 20


def _unique(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError
    return obj


def _decode(raw):
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf8")
    return data


def _tabular(raw, delim):
    # The MMBench image column frequently exceeds the CSV module's 128 KiB limit.
    old = csv.field_size_limit(8 * _MIB)
    try:
        return next(csv.reader([raw.decode("utf-8-sig")], delimiter=delim, strict=True))
    finally:
        csv.field_size_limit(old)


def _rows(file, ext):
    if ext == ".json":
        raw = file.read(64 * _MIB + 1)
        if len(raw) > 64 * _MIB:
            raise ValueError
        try:
            obj = _decode(raw)
        except json.JSONDecodeError:
            # Some BFCL releases use .json for newline-delimited records.
            file.seek(0)
        else:
            if isinstance(obj, dict) and isinstance(obj.get("examples"), list):
                obj = obj["examples"]
            if isinstance(obj, dict) and isinstance(obj.get("data"), list):
                obj = obj["data"]
            yield from obj if isinstance(obj, list) else [obj]
            return
    header = None
    images = {}
    while True:
        offset = file.tell()
        line = file.readline(8 * _MIB + 1)
        if not line:
            break
        if len(line) > 8 * _MIB:
            raise ValueError
        if not line.strip():
            continue
        if ext not in (".csv", ".tsv"):
            yield _decode(line)
            continue
        delim = "," if ext == ".csv" else "\t"
        values = _tabular(line, delim)
        if header is None:
            if len(set(values)) != len(values):
                raise ValueError
            header = values
            continue
        item = dict(zip(header, values, strict=True))
        # Resolve compact MMBench references without retaining image bytes.
        if "image" in item and "index" in item:
            if item["image"] in images:
                saved = file.tell()
                file.seek(images[item["image"]])
                item["image"] = _tabular(file.readline(8 * _MIB + 1), delim)[header.index("image")]
                file.seek(saved)
            else:
                images[item["index"]] = offset
        yield item


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError
    return value.strip()


def _list(value):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not 1 <= len(value) <= 256:
        raise ValueError
    return [_text(part) for part in value]


def _choice(row):
    prompt = _text(row.get("question") or row.get("Question"))
    if row.get("hint") and row["hint"] != "nan":
        prompt = _text(row["hint"]) + "\n" + prompt
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    if "options" in row:
        options = row["options"]
        if isinstance(options, str):
            options = json.loads(options)
        options = _list(options)
    else:
        options = []
        for ch in letters:
            opt = row.get(ch)
            if not opt or opt == "nan":
                break
            options.append(_text(opt))
    if not 2 <= len(options) <= 26:
        raise ValueError
    answer = row.get("answer", row.get("Answer", row.get("answer_index")))
    if (
        "answer_index" in row
        and "answer" not in row
        and "Answer" not in row
        and isinstance(answer, str)
        and answer.isdecimal()
    ):
        answer = int(answer)
    if type(answer) is int and 0 <= answer < len(options):
        answer = letters[answer]
    answer = _text(answer).upper()
    if len(answer) != 1 or answer not in letters[: len(options)]:
        raise ValueError
    lines = [prompt] + [f"{k}. {opt}" for k, opt in zip(letters, options)]
    return dict(prompt="\n".join(lines) + "\nOnly the correct letter.", expected=answer, rubric="exact")


def _visual(row, root, image, png_check, jpeg_check):
    value = _text(row.get("image") or row.get("image_path"))
    if len(value) < 1024 and value.lower().endswith((".jpg", ".jpeg", ".png")):
        return image(root, value)[0]
    if value.startswith("data:image/"):
        prefix, value = value.split(",", 1)
        if prefix not in ("data:image/png;base64", "data:image/jpeg;base64"):
            raise ValueError
    if len(value) > 6 * _MIB:
        raise ValueError
    data = base64.b64decode(value, validate=True)
    if len(data) > 4 * _MIB or len(data) < 24:
        raise ValueError
    if data.startswith(b"\xff\xd8"):
        jpeg_check(data)
        mime = "jpeg"
    else:
        png_check(data)
        mime = "png"
    return f"data:image/{mime};base64,{value}"


def _bfcl(row):
    messages = row["question"]
    if isinstance(messages, list) and len(messages) == 1 and isinstance(messages[0], list):
        messages = messages[0]
    if isinstance(messages, list):
        if len(messages) != 1 or messages[0].get("role") != "user":
            raise ValueError
        messages = messages[0]["content"]
    tools = []
    for spec in row.get("function", row.get("tools", [])):
        fn = spec.get("function", spec)
        schema = fn["parameters"]
        if not isinstance(schema, dict):
            raise ValueError
        if schema.get("type") == "dict":
            schema["type"] = "object"
        tools.append(
            dict(
                type="function",
                function=dict(
                    name=_text(fn["name"]), parameters=schema, description=str(fn.get("description", ""))
                ),
            )
        )
    labels = row.get("ground_truth", row.get("possible_answer"))
    if not 1 <= len(tools) <= 64 or not isinstance(labels, list) or len(labels) > 16:
        raise ValueError
    expected = []
    for label in labels:
        if not isinstance(label, dict) or len(label) != 1:
            raise ValueError
        name, args = next(iter(label.items()))
        if name not in [t["function"]["name"] for t in tools] or not isinstance(args, dict):
            raise ValueError
        expected.append([name, {k: (v if isinstance(v, list) and v else [v]) for k, v in args.items()}])
    return dict(prompt=_text(messages), tools=tools, rubric="bfcl", expected=expected)


def match_calls(case, calls, parse):
    """Check parallel calls by bipartite matching. Never invoke an imported tool."""
    if not isinstance(calls, list) or len(calls) != len(case["expected"]):
        return False
    graph = []
    for call in calls:
        try:
            if call.get("type", "function") != "function":
                return False
            fn = call["function"]
            args = fn["arguments"]
            if isinstance(args, str):
                args = parse(args)
            if not isinstance(args, dict):
                return False
            graph.append(
                [
                    i
                    for i, (name, options) in enumerate(case["expected"])
                    if name == fn["name"]
                    and args.keys() <= options.keys()
                    and all(
                        any(equal_result(args.get(k, ""), choice) for choice in choices)
                        for k, choices in options.items()
                    )
                ]
            )
        except (ValueError, TypeError, KeyError, RecursionError, AttributeError):
            return False

    matched = {}

    def assign(index, visited):
        for option in graph[index]:
            if option not in visited:
                visited.add(option)
                if option not in matched or assign(matched[option], visited):
                    matched[option] = index
                    return True
        return False

    return all(assign(index, set()) for index in range(len(graph)))


def example_calls(case):
    return [
        dict(
            type="function",
            id=f"call_{i}",
            function=dict(name=name, arguments=json.dumps({k: v[0] for k, v in args.items()})),
        )
        for i, (name, args) in enumerate(case["expected"])
    ]


def _code(row, fmt):
    if fmt == "humaneval":
        prompt = _text(row["prompt"])
        entry = _text(row["entry_point"])
        source = _text(row["test"])
    else:
        prompt = _text(row.get("text") or row.get("prompt"))
        source = "\n".join(_list(row["test_list"]))
        # Preserve setup statements for the unsupported-test check. Never execute them.
        if row.get("test_setup_code"):
            source = _text(row["test_setup_code"]) + "\n" + source
        names = re.findall(r"(?m)^\s*assert\s+\(*\s*([A-Za-z]\w*)\s*\(", source)
        entry = row.get("entry_point") or (names[0] if names else "")
    if len(source) > 65536 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,127}", entry):
        raise ValueError
    return dict(
        prompt=prompt + f"\nReturn only a complete pure Python function named {entry}, without imports.",
        expected=None,
        rubric="python_tests",
        entry=entry,
        tests=source,
    )


def _convert(row, fmt):
    if fmt in ("mmlu-pro", "c-eval", "cmmlu", "mmbench"):
        return _choice(row)
    if fmt == "gsm8k":
        question = _text(row["question"])
        answer = str(row["answer"]).split("####")[-1].strip().replace(",", "")
        if not re.fullmatch(r"-?\d+(?:\.\d+)?", answer):
            raise ValueError
        return dict(
            prompt=question + "\nOnly the final numerical answer, no commas.",
            expected=answer,
            rubric="number",
        )
    if fmt == "math-500":
        return dict(
            prompt=_text(row["problem"]) + "\nOnly the final answer, as LaTeX.",
            expected=_text(str(row["answer"])),
            rubric="math_answer",
        )
    if fmt in ("humaneval", "mbpp"):
        return _code(row, fmt)
    if fmt == "bfcl":
        return _bfcl(row)
    if fmt == "ocrbench":
        return dict(
            prompt=_text(row["question"]),
            rubric="ocr",
            expected=_list(row.get("answers") or row.get("answer")),
        )
    if fmt == "longbench":
        context = _text(row["context"])
        prompt = (context + "\n" + _text(row["input"])) if row.get("input") else context
        return dict(prompt=prompt + "\nOnly the final answer.", expected=_list(row["answers"]), rubric="qa")
    if fmt == "ruler":
        return dict(prompt=_text(row["input"]), expected=_list(row["outputs"]), rubric="ruler")
    if fmt in ("humaneval-plus", "mbpp-plus"):
        # Preserve the release's task ID and reject cross-dataset accidental joins.
        prefix = "HumanEval/" if fmt == "humaneval-plus" else "Mbpp/"
        if not _text(row["task_id"]).casefold().startswith(prefix.casefold()):
            raise ValueError("invalid EvalPlus task ID")
        if not row.get("base_input") or not row.get("plus_input"):
            # A public prompt-only export is suitable for an upstream runner, never
            # substitute a small base test set and label those results as Plus.
            return dict(
                prompt=_text(row["prompt"]) + "\nReturn a full pure Python function, no imports.",
                expected=None,
                rubric="harness_only",
            )
        return convert(row, "evalplus")
    return convert(row, fmt)


def load(dataset, fmt, image, png_check, jpeg_check):
    if not dataset:
        raise ValueError("a local dataset is required")
    path = Path(dataset).expanduser()
    ext = path.suffix.lower()
    if ext not in (".json", ".jsonl", ".tsv", ".csv") or path.is_symlink() or not path.is_file():
        raise ValueError("expected a local JSON/JSONL/CSV/TSV file")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    root = path.parent.resolve()
    index = 0
    try:
        with os.fdopen(fd, "rb") as file:
            stat_info = os.fstat(fd)
            if not stat.S_ISREG(stat_info.st_mode) or stat_info.st_size > 4 * 1024 * _MIB:
                raise ValueError
            for index, row in enumerate(_rows(file, ext), 1):
                if not isinstance(row, dict) or index > 250000:
                    raise ValueError
                if fmt == "rag":
                    from .task_retrieval import imported

                    case = imported(row, root)
                else:
                    case = _convert(row, fmt)
                if fmt in ("ocrbench", "mmbench"):
                    case["images"] = [_visual(row, root, image, png_check, jpeg_check)]
                if fmt in ("mmmu", "mathvista", "docvqa"):
                    cells = [
                        row[k]
                        for k in ("image", "image_path", *[f"image_{n}" for n in range(1, 8)])
                        if row.get(k)
                    ]
                    if not cells or len(cells) > 7:
                        raise ValueError
                    case["images"] = [
                        _visual({"image": v}, root, image, png_check, jpeg_check) for v in cells
                    ]
                if row.get("language") in ("en", "zh"):
                    case["language"] = row["language"]
                if row.get("difficulty") in ("easy", "medium", "hard"):
                    case["difficulty"] = row["difficulty"]
                if fmt in ("gpqa-diamond", "aime", "imo", "olympiadbench", "swe-bench-verified"):
                    case.setdefault("difficulty", "hard")
                # No imported field doubles as a storage key or a filesystem path.
                case.update(id=f"{fmt}-{index:06}", format=fmt)
                yield case
            if not index:
                raise ValueError
    except (
        OSError,
        IndexError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        SyntaxError,
        RecursionError,
        csv.Error,
    ):
        raise ValueError(f"invalid {fmt} dataset near record {index or 1}") from None


def _latex(value):
    value = value.strip().strip("$").strip()
    # A terminal boxed answer may follow a derivation. Preserve inner fraction braces.
    if r"\boxed{" in value and value.endswith("}"):
        value = value[value.rfind(r"\boxed{") :]
    if value.startswith(r"\boxed{") and value.endswith("}"):
        value = value[7:-1]
    return (
        re.sub(r"\s+|\\(?:left|right|,)", "", value).replace(r"\dfrac", r"\frac").replace(r"\tfrac", r"\frac")
    )


def _rational(value):
    value = re.sub(r"\\frac\{(-?\d+)\}\{(\d+)\}", r"\1/\2", value)
    if len(value) > 256 or not re.fullmatch(r"-?\d+(?:/\d+|\.\d+)?", value):
        raise ValueError
    return Fraction(value)


def matches(kind, value, expected):
    if kind == "math_answer":
        a, b = _latex(value), _latex(str(expected))
        if a == b:
            return True
        try:
            return _rational(a) == _rational(b)
        except (ValueError, ZeroDivisionError):
            return False
    norm = " ".join(value.casefold().split())
    refs = [" ".join(part.casefold().split()) for part in expected]
    if kind == "ruler":
        return all(
            part in norm
            if re.search("[一-鿿]", part)
            else re.search(r"(?<!\w)" + re.escape(part) + r"(?!\w)", norm)
            for part in refs
        )
    if kind == "ocr":
        return any(part in norm for part in refs)
    return norm in refs
