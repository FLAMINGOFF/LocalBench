"""Data-only bridges to independent evaluators. Never import, download or run a harness."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
from contextlib import contextmanager
from itertools import islice, zip_longest
from pathlib import Path
from shutil import rmtree

from . import swe, task_imports, tasks

# IDs refer to the named upstream tasks. A fresh inference plan cannot consume
# free-text responses in place of token probabilities or embedding vectors.
_LM = {
    "mmlu-pro": "mmlu_pro",
    "gpqa-diamond": "gpqa_diamond_zeroshot",
    "c-eval": "ceval-valid",
    "cmmlu": "cmmlu",
    "gsm8k": "gsm8k",
    "math-500": "minerva_math500",
    "aime": "aime24",
    "truthfulqa": "truthfulqa_mc1",
}
_PLUS = {"humaneval-plus": "humaneval", "mbpp-plus": "mbpp"}
_NATIVE = {
    "ifeval": "google-research/google-research",
    "livecodebench": "LiveCodeBench/LiveCodeBench",
    "swe-bench-verified": "SWE-bench/SWE-bench",
    "mmmu": "MMMU-Benchmark/MMMU",
    "ocrbench": "Yuliang-Liu/MultimodalOCR",
    "longbench": "THUDM/LongBench",
    "ruler": "NVIDIA/RULER",
    "bfcl": "ShishirPatil/gorilla",
    "mteb": "embeddings-benchmark/mteb",
}
STANDARDS = tuple((*_LM, *_PLUS, *_NATIVE))
_TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}")
_MAX = 128 << 20


def _tag(value):
    if not isinstance(value, str) or not _TAG.fullmatch(value) or ".." in value:
        raise ValueError("Expected a short revision, split or task name")
    return value


def profile(fmt, task=None, split=None):
    if fmt not in STANDARDS:
        raise ValueError("Unsupported standard")
    default = {
        "ruler": "niah_single_1",
        "longbench": "hotpotqa",
        "bfcl": "simple_python",
        "mteb": "SciFact",
        "livecodebench": "release_v5",
    }
    task = _tag(task or _LM.get(fmt, default.get(fmt, fmt)))
    split = _tag(split or ("validation" if fmt in ("c-eval", "mmmu") else "test"))
    if fmt in _LM and task not in ([_LM[fmt]] if fmt != "aime" else ["aime", "aime24", "aime25"]):
        raise ValueError("Invalid lm-eval task variant")
    mode = "predictions"
    repo = _NATIVE.get(fmt, "evalplus/evalplus" if fmt in _PLUS else "EleutherAI/lm-evaluation-harness")
    filename = "predictions.jsonl"
    if fmt in _LM:
        mode = "rerun"
        command = [
            "lm_eval",
            "--model",
            "hf",
            "--model_args",
            "pretrained=/model",
            "--tasks",
            task,
            "--output_path",
            "/results",
            "--log_samples",
        ]
    elif fmt in _PLUS:
        command = ["evalplus.evaluate", "--dataset", _PLUS[fmt], "--samples", "/bridge/predictions.jsonl"]
    elif fmt == "ifeval":
        command = [
            "python",
            "-m",
            "instruction_following_eval.evaluation_main",
            "--input_data=/bridge/input.jsonl",
            "--input_response_data=/bridge/predictions.jsonl",
            "--output_dir=/results",
        ]
    elif fmt == "livecodebench":
        filename = "predictions.json"
        command = [
            "python",
            "-m",
            "lcb_runner.runner.custom_evaluator",
            "--scenario",
            "codegeneration",
            "--custom_output_file",
            "/bridge/predictions.json",
            "--release_version",
            task,
            "--n",
            "1",
        ]
    elif fmt == "swe-bench-verified":
        command = [
            "python",
            "-m",
            "swebench.harness.run_evaluation",
            "--dataset_name",
            "princeton-nlp/SWE-bench_Verified",
            "--split",
            split,
            "--predictions_path",
            "/bridge/predictions.jsonl",
            "--max_workers",
            "1",
            "--run_id",
            "localbench",
        ]
    elif fmt == "mmmu":
        filename = "predictions.json"
        command = [
            "python",
            "main_eval_only.py",
            "--output_path",
            "/bridge/predictions.json",
            "--answer_path",
            "./answer_dict_test.json" if split == "test" else "./answer_dict_val.json",
        ]
    elif fmt == "ruler":
        filename = f"predictions/{task}.jsonl"
        command = [
            "python",
            "scripts/eval/evaluate.py",
            "--data_dir",
            "/bridge/predictions",
            "--benchmark",
            "synthetic",
        ]
    elif fmt == "longbench":
        filename = f"pred/localbench/{task}.jsonl"
        command = ["python", "eval.py", "--model", "localbench"]
    elif fmt == "bfcl":
        mode = "adapter_required"
        command = [
            "bfcl",
            "evaluate",
            "--model",
            "LOCAL_MODEL",
            "--test-category",
            task,
            "--result-dir",
            "/bridge/results",
            "--partial-eval",
        ]
    elif fmt == "mteb":
        mode = "rerun"
        command = ["mteb", "evaluate", "-m", "/model", "-t", task, "--output-folder", "/results"]
    else:
        filename = "predictions.json"
        mode = "rerun"
        command = [
            "python",
            "./scripts/monkey.py",
            "--image_folder",
            "./OCRBench_Images",
            "--OCRBench_file",
            "./OCRBench/OCRBench.json",
            "--save_name",
            "LocalBench_OCRBench",
            "--num_workers",
            "1",
        ]
    return dict(
        standard=fmt,
        task=task,
        split=split,
        repository="https://github.com/" + repo,
        mode=mode,
        prediction_file=filename,
        argv=command,
        execution="external_only",
        requires_isolation=True,
        official_score=False,
    )


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _encode(value):
    return json.dumps(
        value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True
    ).encode()


def _lines(objects):
    payload = bytearray()
    for obj in objects:
        payload.extend(_encode(obj) + b"\n")
        if len(payload) > _MAX:
            raise ValueError("Bridge output exceeds 128 MiB")
    return bytes(payload)


def write(path, contents):
    if len(contents) > _MAX:
        raise ValueError("File too large")
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as f:
        f.write(contents)


@contextmanager
def new_folder(path):
    directory = Path(path).expanduser().absolute()
    directory.mkdir(mode=0o700)
    try:
        yield directory
    except BaseException:
        rmtree(directory)
        raise


def _read(path):
    return tasks._read(Path(path).expanduser(), _MAX)


def _records(raw):
    if raw.lstrip().startswith(b"["):
        items = task_imports._decode(raw)
    else:
        items = [task_imports._decode(v) for v in raw.splitlines() if v.strip()]
    if not items or len(items) > 250000 or not all(isinstance(x, dict) for x in items):
        raise ValueError("Expected a nonempty list of records")
    return items


def _unique(items, key):
    result = {}
    for row in items:
        value = key(row)
        if (
            not isinstance(value, (str, int))
            or isinstance(value, bool)
            or not str(value).strip()
            or len(str(value)) > 65536
            or str(value) in result
        ):
            raise ValueError("Invalid or duplicate item key")
        result[str(value)] = row
    return result


def _id(row, index):
    for key in ("task_id", "question_id", "instance_id", "_id", "id", "key", "index", "query_id"):
        if row.get(key) is not None:
            v = row[key]
            if type(v) not in (str, int) or len(str(v)) > 512 or not str(v).strip():
                raise ValueError("Invalid source ID")
            return str(v)
    return str(index)


def _responses(args, home):
    if args.responses:
        return _unique(_records(_read(args.responses)), lambda r: r["id"]), None
    if not args.run:
        return None, None
    from . import review
    from .lab_cli import _load

    run = review._runs([args.run])[0]
    with review._db(home, "lab.sqlite3") as db:
        report = _load(db, run)
    if report.get("synthetic") is not False or report.get("status") != "complete":
        raise ValueError("A completed non-demo session is required")
    choices = [
        r for r in report["rows"] if r["suite"] == "custom" and (not args.model or r["model"] == args.model)
    ]
    if len(choices) != 1:
        raise ValueError("Select one retained custom model with --model")
    active = choices[0]
    samples = _unique((r for r in active["samples"] if r["repeat"] == args.repeat), lambda r: r["id"])

    def selected():
        total = 0
        for row in review._sidecar(review._directory(home), run):
            if (
                row.get("suite") != "custom"
                or row["model"] != active["model"]
                or row["repeat"] != args.repeat
            ):
                continue
            original = samples.get(row["id"])
            if not original or original["digest"] != row.get("digest") or original["status"] == "error":
                raise ValueError("Retained answer does not match a completed sample")
            total += len(row.get("response", "").encode())
            if total > _MAX:
                raise ValueError("Responses exceed bundle limit")
            yield row

    return _unique(selected(), lambda r: r["id"]), run


def _code(value):
    block = re.fullmatch(r"\s*```(?:python|py)?[ \t]*\r?\n(.*?)\r?\n```\s*", value, re.I | re.S)
    return block[1] if block else value


def _prediction(fmt, row, case, ident, answer, run):
    text = answer["response"]
    if not isinstance(text, str):
        raise ValueError("Expected a textual response")
    if fmt in _PLUS:
        return dict(task_id=ident, solution=_code(text))
    if fmt == "ifeval":
        return dict(prompt=row["prompt"], response=text)
    if fmt == "swe-bench-verified":
        swe._ids([ident])
        return dict(instance_id=ident, model_patch=swe._patch(text), model_name_or_path="localbench-" + run)
    if fmt == "livecodebench":
        code = _code(text)
        # The local pure-function exercise and upstream console/LeetCode submissions
        # have different entry points. The wrapper is only exported as inert text.
        if case.get("mode") == "stdin" and re.search(r"(?m)^def solve\s*\(", code):
            code += "\n\nimport sys\nprint(solve(sys.stdin.read()))\n"
        return dict(question_id=ident, code_list=[code])
    if fmt == "ruler":
        return dict(
            index=row["index"],
            input=row["input"],
            pred=text,
            outputs=row["outputs"],
            others=row.get("others", {}),
        )
    if fmt == "longbench":
        return dict(
            pred=text,
            answers=row["answers"],
            all_classes=row.get("all_classes"),
            length=row.get("length", len(row["context"])),
        )
    if fmt == "ocrbench":
        # Keep ground-truth strings and original local image identifier, never inline bytes.
        return dict(
            id=ident,
            question=row["question"],
            answers=case["expected"],
            predict=text,
            dataset_name=row.get("dataset_name", ""),
            type=row.get("type", ""),
        )
    if fmt == "bfcl":
        calls = []
        for call in answer["tool_calls"]:
            fn = call["function"]
            arguments = fn["arguments"]
            if isinstance(arguments, str):
                arguments = tasks._parse(arguments)
            if not isinstance(arguments, dict) or not isinstance(fn["name"], str):
                raise ValueError("Invalid tool call")
            calls.append({fn["name"]: arguments})
        return dict(id=ident, result=calls or text)
    if fmt == "mmmu":
        return text.strip()
    return dict(id=ident, response=text)


def _selection(args, home, plan):
    fmt = plan["standard"]
    if args.limit is not None and args.limit < 0 or args.repeat < 1:
        raise ValueError("Invalid limit or repeat")
    source = Path(args.dataset).expanduser()
    data = _read(source)
    corpus_sha = digest(data)
    raw = task_imports._rows(io.BytesIO(data), source.suffix.lower())
    selection = islice(raw, args.limit or None)
    cases = tasks.iter_cases("custom", dataset=source, format=fmt, limit=args.limit)
    responses, retained = _responses(args, home)
    if responses is None and plan["mode"] != "rerun":
        raise ValueError("Supply --run or --responses for prediction scoring")
    if not retained:
        retained = corpus_sha[:32]
    index = []
    mapped = {}
    inputs = []
    seen_prompts = set()
    for i, (row, case) in enumerate(zip_longest(selection, cases), 1):
        if row is None or case is None:
            raise ValueError("Selection mismatch")
        ident = _id(row, i)
        if ident in mapped:
            raise ValueError("Duplicate source ID")
        mapped[ident] = None
        if fmt == "ifeval":
            if case["prompt"] in seen_prompts:
                raise ValueError("IFEval needs unique prompts")
            seen_prompts.add(case["prompt"])
            inputs.append(row)
        if responses is not None:
            key = case["id"] if args.run else ident
            if key not in responses:
                raise ValueError("Prediction missing for a selected ID")
            answer = responses.pop(key)
            if args.run and answer.get("digest") != case["digest"]:
                raise ValueError("Changed selection or mismatched dataset revision")
            mapped[ident] = _prediction(fmt, row, case, ident, answer, retained)
        index.append(dict(id=ident, digest=case["digest"], prediction=digest(_encode(mapped[ident]))))
    if responses or not index or digest(_read(source)) != corpus_sha:
        raise ValueError("Unexpected predictions or changed dataset")
    files = {"index.jsonl": _lines(index)}
    if inputs:
        files["input.jsonl"] = _lines(inputs)
    if any(v is not None for v in mapped.values()):
        name = plan["prediction_file"]
        if fmt == "mmmu":
            files[name] = _encode(mapped)
        elif name.endswith(".json"):
            files[name] = _encode(list(mapped.values()))
        else:
            files[name] = _lines(mapped.values())
    return files, corpus_sha, len(index)


def export(args, home):
    plan = profile(args.format, args.task, args.split)
    if args.model and not args.run or args.repeat != 1 and not args.run:
        raise ValueError("Model and repeat filters require retained answers")
    revision = _tag(args.revision)
    files, source, count = _selection(args, home, plan)
    manifest = dict(
        version=1,
        **plan,
        revision=revision,
        count=count,
        dataset_sha256=source,
        files={name: digest(data) for name, data in files.items()},
        source="retained" if args.run else "local",
    )
    encoded = _encode(manifest)
    with new_folder(args.out) as root:
        for path, data in files.items():
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            write(target, data)
        write(root / "manifest.json", encoded)
    return dict(bundle=str(root), manifest_sha256=digest(encoded), count=count, **plan)


def _bundle(path, expected_sha=None):
    root = Path(path).expanduser()
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Use the original bridge folder")
    raw = _read(root / "manifest.json")
    if expected_sha and digest(raw) != expected_sha:
        raise ValueError("Manifest digest mismatch")
    obj = task_imports._decode(raw)
    plan = profile(obj["standard"], obj["task"], obj["split"])
    if obj["version"] != 1 or any(obj[k] != v for k, v in plan.items()):
        raise ValueError("Unsupported or changed plan")
    _tag(obj["revision"])
    if type(obj["count"]) is not int or not 1 <= obj["count"] <= 250000:
        raise ValueError("Invalid item count")
    allowed = {"index.jsonl", plan["prediction_file"]}
    if plan["standard"] == "ifeval":
        allowed.add("input.jsonl")
    if set(obj["files"]) != allowed and not (
        plan["mode"] == "rerun" and set(obj["files"]) == {"index.jsonl"}
    ):
        raise ValueError("Unexpected bridge file list")
    files = {}
    for name, sha in obj["files"].items():
        target = root / name
        if not target.resolve().is_relative_to(root.resolve()):
            raise ValueError("Invalid bridge path")
        files[name] = _read(target)
        if digest(files[name]) != sha:
            raise ValueError("Changed bridge file")
    index = _unique(_records(files["index.jsonl"]), lambda x: x["id"])
    if len(index) != obj["count"]:
        raise ValueError("Changed index count")
    preds = {}
    name = plan["prediction_file"]
    if name in files:
        values = task_imports._decode(files[name]) if plan["standard"] == "mmmu" else _records(files[name])
        preds = values if isinstance(values, dict) else dict(zip(index, values, strict=True))
        if set(preds) != set(index) or any(
            digest(_encode(v)) != index[i]["prediction"] for i, v in preds.items()
        ):
            raise ValueError("Prediction index mismatch")
    return obj, digest(raw), index, preds, files


def _number(n, maximum=1, minimum=0):
    if type(n) not in (int, float) or not math.isfinite(n) or not minimum <= n <= maximum:
        raise ValueError("Score out of range")
    return n


def _joined(actual, expected):
    if set(actual) != set(expected):
        raise ValueError("The set of result IDs differs from the selected dataset")
    return actual


def _rate(passed, checked="id_and_prediction", metric="accuracy"):
    if not passed or any(type(p) is not bool for p in passed):
        raise ValueError("Expected explicit item verdicts")
    return dict(
        validation=checked,
        metric=metric,
        passed=sum(passed),
        total=len(passed),
        score=sum(passed) / len(passed),
    )


def _strict(data, preds, inputs):
    rows = _unique(_records(data), lambda v: v["prompt"])
    expected = _unique(preds.values(), lambda v: v["prompt"])
    questions = _unique(_records(inputs), lambda v: v["prompt"])
    _joined(rows, expected)
    _joined(rows, questions)
    passes = []
    flags = []
    for prompt, row in rows.items():
        follow = row["follow_instruction_list"]
        if (
            row["response"] != expected[prompt]["response"]
            or not isinstance(follow, list)
            or not follow
            or not all(type(v) is bool for v in follow)
            or row["follow_all_instructions"] is not all(follow)
            or row["instruction_id_list"] != questions[prompt]["instruction_id_list"]
            or len(row["instruction_id_list"]) != len(follow)
        ):
            raise ValueError("Inconsistent IFEval instruction or response")
        passes.append(all(follow))
        flags.extend(follow)
    return dict(
        **_rate(passes, metric="prompt_accuracy"),
        instruction_accuracy=sum(flags) / len(flags),
        instructions=len(flags),
    )


def _evalplus(obj, preds):
    passed = []
    base = []
    for key, values in _joined(obj["eval"], preds).items():
        if not isinstance(values, list) or len(values) != 1:
            raise ValueError("Use single-sample EvalPlus results")
        row = values[0]
        if row["solution"] != preds[key]["solution"] or row["task_id"] != key:
            raise ValueError("EvalPlus submission mismatch")
        a, b = row["base_status"], row["plus_status"]
        if a not in ("pass", "fail", "timeout") or b not in ("pass", "fail", "timeout"):
            raise ValueError("Both base and plus tests are required")
        base.append(a == "pass")
        passed.append(a == b == "pass")
    return dict(**_rate(passed, metric="plus_pass@1"), base_pass_at_1=sum(base) / len(base))


def _lm(obj, task):
    sections = [table[task] for table in (obj.get("results", {}), obj.get("groups", {})) if task in table]
    if not sections:
        raise ValueError("lm-eval result has no matching task")
    metrics = {}
    for section in sections:
        for key, value in section.items():
            if key.split(",")[0] in (
                "acc",
                "acc_norm",
                "exact_match",
                "exact-match",
                "pass_at_1",
                "acc_per_char",
            ):
                if key in metrics and metrics[key] != value:
                    raise ValueError("Conflicting lm-eval metrics")
                metrics[key] = _number(value)
    if not metrics:
        raise ValueError("No supported lm-eval score")
    n = obj.get("n-samples", {}).get(task, {}).get("effective")
    if n is not None and (type(n) is not int or n <= 0):
        raise ValueError("Invalid lm-eval sample count")
    return dict(validation="aggregate_only", metrics=metrics, total=n)


def _native(raw, plan, preds, files, index):
    fmt, task = plan["standard"], plan["task"]
    if fmt == "ifeval":
        return _strict(raw, preds, files["input.jsonl"])
    if fmt == "swe-bench-verified":
        raise ValueError("Use SWE summary")
    if fmt == "ruler":
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
        fields = _unique(
            [
                {"name": row[0], "values": row}
                for row in rows
                if row and row[0] in ("Tasks", "Score", "Nulls")
            ],
            lambda x: x["name"],
        )
        tasks_ = fields["Tasks"]["values"]
        if tasks_.count(task) != 1:
            raise ValueError("RULER task mismatch")
        idx = tasks_.index(task)
        score = _number(float(fields["Score"]["values"][idx]), 100)
        return dict(validation="aggregate_only", metric="ruler", score=score / 100)
    if fmt == "bfcl":
        summary = _records(raw)[0]
        correct, total = summary["correct_count"], summary["total_count"]
        if (
            type(correct) is not int
            or type(total) is not int
            or not 0 <= correct <= total
            or total != len(preds)
            or abs(correct / total - _number(summary["accuracy"])) > 0.0001
        ):
            raise ValueError("BFCL category count mismatch")
        return dict(
            validation="aggregate_only", total=total, passed=correct, score=correct / total, metric="accuracy"
        )
    obj = task_imports._decode(raw)
    if fmt in _LM:
        return _lm(obj, task)
    if fmt in _PLUS:
        return _evalplus(obj, preds)
    if fmt == "livecodebench":
        rows = _joined(_unique(obj, lambda v: v["question_id"]), preds)
        passed = []
        for key, row in rows.items():
            if row["code_list"] != preds[key]["code_list"] or len(row["graded_list"]) != 1:
                raise ValueError("LiveCodeBench solution mismatch")
            passed.append(row["graded_list"][0])
        return _rate(passed, metric="pass@1")
    if fmt == "ocrbench":
        rows = _joined(_unique(obj, lambda v: v["id"]), preds)
        passed = []
        for key, row in rows.items():
            if (
                row["predict"] != preds[key]["predict"]
                or row["question"] != preds[key]["question"]
                or type(row["result"]) is not int
                or row["result"] not in (0, 1)
            ):
                raise ValueError("OCRBench prediction mismatch")
            passed.append(bool(row["result"]))
        return _rate(passed)
    if fmt == "mmmu":
        all_ = obj["Overall"]
        if type(all_["num"]) is not int or all_["num"] != len(index):
            raise ValueError("MMMU denominator mismatch")
        return dict(
            validation="aggregate_only", metric="accuracy", total=len(index), score=_number(all_["acc"])
        )
    if fmt == "mteb":
        if obj["task_name"] != task:
            raise ValueError("Wrong MTEB task")
        scores = obj["scores"][plan["split"]]
        if not isinstance(scores, list) or not scores:
            raise ValueError("Missing MTEB splits")
        values = [_number(v["main_score"], 1, -1) for v in scores]
        return dict(validation="aggregate_only", metric="main_score", subsets=values)
    if fmt == "longbench":
        return dict(
            validation="aggregate_only", metric="longbench_" + task, score=_number(obj[task], 100) / 100
        )
    raise ValueError("No supported native report")


def import_result(args):
    plan, sha, index, preds, files = _bundle(args.bundle, args.manifest_sha256)
    raw = _read(args.report)
    if args.normalized:
        if not preds:
            raise ValueError("Item imports require exported predictions")
        obj = task_imports._decode(raw)
        if (
            obj["manifest_sha256"] != sha
            or obj["standard"] != plan["standard"]
            or obj["revision"] != plan["revision"]
        ):
            raise ValueError("Result and manifest mismatch")
        items = _joined(_unique(obj["items"], lambda v: v["id"]), index)
        if any(v["prediction_sha256"] != index[k]["prediction"] for k, v in items.items()):
            raise ValueError("Prediction checksum mismatch")
        metrics = _rate([v["passed"] for v in items.values()], "normalized_ids")
    elif plan["standard"] == "swe-bench-verified":
        metrics = dict(
            validation="id_and_model", **swe.summary(args.report, args.bundle / plan["prediction_file"])
        )
        if metrics["predictions_sha256"] != plan["files"][plan["prediction_file"]] or digest(
            _read(args.report)
        ) != digest(raw):
            raise ValueError("SWE files changed")
    else:
        metrics = _native(raw, plan, preds, files, index)
    result = dict(
        standard=plan["standard"],
        task=plan["task"],
        revision=plan["revision"],
        split=plan["split"],
        selected=len(index),
        manifest_sha256=sha,
        report_sha256=digest(raw),
        official_score=False,
        externally_supplied=True,
        **metrics,
    )
    if args.out:
        write(args.out.expanduser(), _encode(result) + b"\n")
    return result
