"""Version-specific adapters for licensed, user-supplied local benchmark rows."""

import ast
import hashlib
import json
import math
import random
import re


def _text(v):
    if v is None or not isinstance(v, (str, float, int)) or not str(v).strip():
        raise ValueError
    return str(v).strip()


def _items(v):
    if not isinstance(v, list):
        v = [v]
    if not 1 <= len(v) <= 256:
        raise ValueError
    return [_text(s) for s in v]


def _record(q, expected, kind="qa", **extras):
    return dict(prompt=_text(q), expected=expected, rubric=kind, **extras)


def _choice(q, choices, key):
    options = _items(choices)
    if not 2 <= len(options) <= 26:
        raise ValueError
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[: len(options)]
    if isinstance(key, str) and key in options and key not in letters:
        key = options.index(key)
    if isinstance(key, int) and 0 <= key < len(options):
        key = letters[key]
    if key not in letters or len(key) != 1:
        raise ValueError
    prompt = _text(q) + "\n" + "\n".join(f"{letter}. {v}" for letter, v in zip(letters, options))
    return _record(prompt + "\nOnly the letter.", key, "exact")


def _vector(row):
    if "sentence1" in row:
        score = float(row["score"])
        if not math.isfinite(score):
            raise ValueError
        q = _text(row["sentence1"])
        return _record(q, {"item": score}, "sts", query=q, documents={"item": _text(row["sentence2"])})
    q = _text(row["query"])
    docs = row.get("documents", row.get("corpus"))
    if isinstance(docs, list):
        docs = {str(x.get("_id", x.get("id", i))): x for i, x in enumerate(docs)}
    if not isinstance(docs, dict) or not 1 <= len(docs) <= 10000:
        raise ValueError
    items = {}
    for ident, item in docs.items():
        items[str(ident)] = (
            _text(item.get("title", "") + " " + item["text"]) if isinstance(item, dict) else _text(item)
        )
    labels = row["qrels"]
    if isinstance(labels, list):
        labels = {str(key): 1 for key in labels}
    qrels = {str(k): float(v) for k, v in labels.items()}
    if (
        not qrels.keys() <= items.keys()
        or not any(x > 0 for x in qrels.values())
        or any(not 0 <= x <= 100 for x in qrels.values())
    ):
        raise ValueError
    return _record(q, qrels, "ranking", query=q, documents=items)


def _visual(row, fmt):
    q = _text(row.get("question", row.get("query")))
    if fmt == "docvqa":
        return _record(q, _items(row["answers"]), "anls")
    options = row.get("options") or row.get("choices")
    if isinstance(options, str):
        # String arrays in the original MMMU serialization use single quotes.
        if len(options) > 32768:
            raise ValueError
        tree = ast.parse(options, mode="eval").body
        if not isinstance(tree, ast.List) or not all(isinstance(v, ast.Constant) for v in tree.elts):
            raise ValueError
        options = [v.value for v in tree.elts]
    key = _text(row["answer"])
    if options:
        return _choice(q, options, key)
    if fmt == "mathvista" and row.get("answer_type") in ("float", "integer"):
        digits = int(row.get("precision") or 0)
        if not 0 <= digits <= 12 or not math.isfinite(float(key)):
            raise ValueError
        return _record(
            q + "\nOnly the number.", key, "number", tolerance=0 if not digits else 0.5 * 10 ** (-digits)
        )
    return _record(q, [key])


def _functions(row, fmt):
    if fmt == "evalplus":
        prompt = _text(row["prompt"])
        name = _text(row["entry_point"])
        args = []
        labels = []
        missing = False
        for prefix in ("base", "plus"):
            ins = row.get(prefix + "_input", [])
            outs = row.get(prefix + "_output")
            if not isinstance(ins, list):
                raise ValueError
            if outs is None and ins:
                missing = True
            if outs is not None and (not isinstance(outs, list) or len(outs) != len(ins)):
                raise ValueError
            args.extend(ins)
            labels.extend(outs or [])
        if not args and row.get("test"):
            return _record(
                prompt + "\nReturn a full pure function, no imports.",
                None,
                "python_tests",
                entry=name,
                tests=_text(row["test"]),
                human=True,
            )
        reference = _text(row["canonical_solution"]) if missing else None
        if reference and not reference.startswith("def "):
            reference = row["prompt"].rstrip() + "\n" + row["canonical_solution"]
        mode = "function"
    else:
        prompt = _text(row["question_content"])
        metadata = row.get("metadata") or {}
        if isinstance(metadata, str):
            metadata = json.loads(metadata)
        name = metadata.get("func_name") or "main"
        mode = "function" if metadata.get("func_name") else "stdin"
        args = []
        labels = []
        reference = None
        for field in ("public_test_cases", "private_test_cases"):
            rows = row.get(field, [])
            if isinstance(rows, str):
                # Never deserialize the encoded Python pickles in older exports.
                if not rows.strip().startswith("["):
                    if field == "private_test_cases":
                        continue
                    raise ValueError
                rows = json.loads(rows)
            for test in rows:
                if mode == "stdin":
                    args.append([str(test["input"])])
                    labels.append(str(test["output"]).strip())
                else:
                    inputs = test["input"]
                    args.append(
                        [json.loads(s) for s in inputs.splitlines()] if isinstance(inputs, str) else inputs
                    )
                    y = test["output"]
                    labels.append(json.loads(y) if isinstance(y, str) else y)
    if (
        not re.fullmatch(r"[A-Za-z][A-Za-z_0-9]{0,127}", name)
        or not 1 <= len(args) <= 4096
        or not all(isinstance(a, list) for a in args)
    ):
        raise ValueError
    if mode == "stdin":
        # No program-level evaluation: adapt the console task to a pure string function.
        name = "solve"
        instruction = "Return only def solve(data) taking the entire stdin string and returning the stdout string. No imports or printing."
    else:
        instruction = f"Return one complete pure Python function named {name}, without imports."
    return _record(
        prompt + "\n" + instruction,
        None,
        "python_tests",
        entry=name,
        inputs=args,
        outputs=labels,
        reference=reference,
        mode=mode,
    )


def convert(row, fmt):
    if fmt == "gpqa-diamond":
        right = _text(row["Correct Answer"])
        choices = [right, *[_text(row[f"Incorrect Answer {i}"]) for i in (1, 2, 3)]]
        if len(set(choices)) != 4:
            raise ValueError
        q = _text(row["Question"])
        random.Random(hashlib.sha256(q.encode()).hexdigest()).shuffle(choices)
        return _choice(q, choices, choices.index(right))
    if fmt == "bbh":
        return _record(row["input"], _items(row["target"]))
    if fmt == "arc":
        choice = row["choices"]
        return _choice(row["question"], choice["text"], choice["label"].index(row["answerKey"]))
    if fmt == "hellaswag":
        return _choice(row["ctx"], row["endings"], int(row["label"]))
    if fmt in ("aime", "imo", "olympiadbench"):
        q = _text(row.get("problem") or row.get("question"))
        answer = row.get("final_answer", row.get("answer"))
        if answer is None or answer == [] or row.get("is_proving") is True:
            solution = row.get("solution", answer)
            return _record(q, "\n".join(_items(solution)), "local_judge")
        values = _items(answer)
        if fmt == "aime":
            if not re.fullmatch(r"\d{1,3}", values[0]):
                raise ValueError
            return _record(q + "\nOnly the integer.", int(values[0]), "math_answer")
        return (
            _record(q + "\nOnly the final value.", values[0], "math_answer")
            if len(values) == 1
            else _record(q, values, "ruler")
        )
    if fmt in ("evalplus", "livecodebench"):
        return _functions(row, fmt)
    if fmt == "swe-bench-verified":
        files = row.get("files", {})
        if (
            not isinstance(files, dict)
            or len(files) > 128
            or not all(isinstance(v, str) for v in files.values())
        ):
            raise ValueError
        prompt = _text(row["problem_statement"]) + "\n" + "\n".join(f"--- {k}\n{v}" for k, v in files.items())
        return _record(
            prompt + "\nReturn a unified diff with a/ and b/ paths.",
            _text(row["patch"]),
            "patch",
            files=files,
            instance_id=row.get('instance_id'),
        )
    if fmt == "ifeval":
        tags = row["instruction_id_list"]
        kwargs = row["kwargs"]
        if (
            not isinstance(tags, list)
            or not 1 <= len(tags) <= 64
            or not isinstance(kwargs, list)
            or len(tags) != len(kwargs)
        ):
            raise ValueError
        return _record(row["prompt"], None, "ifeval", constraints=list(zip(tags, kwargs)))
    if fmt == "longbench-v2":
        return _choice(
            _text(row["context"]) + "\n" + _text(row["question"]),
            [row[f"choice_{k}"] for k in "ABCD"],
            row["answer"],
        )
    if fmt == "infinitebench":
        q = _text(row["context"]) + "\n" + _text(row["input"])
        options = row.get("options")
        answers = _items(row["answer"] if "answer" in row else row["answers"])
        return _choice(q, options, answers[0]) if options else _record(q, answers)
    if fmt in ("mmmu", "mathvista", "docvqa"):
        return _visual(row, fmt)
    if fmt in ("mteb", "beir"):
        return _vector(row)
    if fmt == "truthfulqa":
        choices = row["mc1_targets"]
        labels = choices["labels"]
        if labels.count(1) != 1 or len(labels) != len(choices["choices"]):
            raise ValueError
        return _choice(row["question"], choices["choices"], labels.index(1))
    if fmt == "halueval":
        q = _text(row.get("question") or row.get("document") or row.get("dialogue"))
        if "hallucination" in row:
            claim = _text(row["answer"])
            answer = _text(row["hallucination"]).lower()
        else:
            wrong = bool(hashlib.sha256(q.encode()).digest()[0] % 2)
            fields = ("answer", "summary", "response")
            claim = _text(
                next(
                    (
                        row.get(("hallucinated_" if wrong else "right_") + k)
                        for k in fields
                        if row.get(("hallucinated_" if wrong else "right_") + k)
                    ),
                    None,
                )
            )
            answer = "yes" if wrong else "no"
        if answer not in ("yes", "no"):
            raise ValueError
        return _record(
            f"{row.get('knowledge', '')}\n{q}\nClaim: {claim}\nIs the claim hallucinated? Only yes or no.",
            [answer],
        )
    raise ValueError("unknown benchmark format")
