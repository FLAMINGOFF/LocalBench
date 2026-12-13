"""Private benchmark curation. Never persist embeddings or include answers in scan output."""

from __future__ import annotations

import base64
import itertools
import math
import re
from collections import defaultdict
from itertools import islice

from . import endpoints, task_audit, task_quality, tasks
from .task_harness import (
    _lines,
    _read,
    _records,
    _responses,
    _unique,
    digest,
    new_folder,
    write,
)


def score(args, home):
    root = args.bundle.expanduser()
    if root.is_symlink() or not root.is_dir() or args.repeat < 1:
        raise ValueError("Invalid held-out pack or repeat")
    responses, _ = _responses(args, home)
    keys = _unique(tasks.Dataset(root / "key.jsonl"), lambda c: c["id"])
    dataset = _unique(tasks.Dataset(root / "dataset.jsonl"), lambda c: c["id"])
    if not set(keys) == set(dataset) == set(responses):
        raise ValueError("Incomplete or unexpected held-out responses")
    scores = []
    groups = defaultdict(list)
    for ident, case in keys.items():
        q = dataset[ident]
        answer = responses[ident]
        if (
            q["rubric"] != "unscored"
            or case["rubric"] != "number"
            or q["prompt"] != case["prompt"]
            or (args.run and q["digest"] != answer.get("digest"))
            or not isinstance(answer["response"], str)
        ):
            raise ValueError("Held-out query or run digest mismatch")
        value = answer["response"].strip()
        result = tasks._score(case, value)[0]
        groups[case["family"]].append((result, value, case["expected"]))
        scores.append(dict(id=ident, passed=result))
    signals = 0
    for pair in groups.values():
        if len(pair) != 2 or pair[0][2] == pair[1][2]:
            raise ValueError("Invalid counterfactual pair")
        signals += int(pair[0][1] == pair[1][1] and pair[0][0] != pair[1][0])
    return dict(
        count=len(scores),
        passed=sum(s["passed"] for s in scores),
        pairs=len(groups),
        both_correct=sum(a[0] and b[0] for a, b in groups.values()),
        unchanged_wrong_signals=signals,
        training_exposure_proven=False,
        items=scores,
    )


def _vectors(texts, args):
    client = endpoints.Client("openai", args.embedding_model, url=args.embedding_url, anonymous=True)
    vectors = []
    try:
        for i in range(0, len(texts), 16):
            chunk = texts[i : i + 16]
            rows = client.embeddings(chunk)["vectors"]
            if len(rows) != len(chunk):
                raise ValueError("Missing embedding")
            for row in rows:
                if (
                    not 1 <= len(row) <= 8192
                    or vectors
                    and len(row) != len(vectors[0])
                    or not math.hypot(*row)
                ):
                    raise ValueError("Invalid embedding dimensions")
                vectors.append(row)
    finally:
        client.close()
    return vectors


def _terms(s):
    normalized = task_audit._normalize(s)
    folded = re.sub(r"\s+", " ", normalized)
    return {folded[i : i + 3] for i in range(max(1, len(folded) - 2))}


def compare(args):
    if (
        not 0 < args.threshold <= 1
        or not 1 <= args.limit <= 512
        or bool(args.embedding_url) != bool(args.embedding_model)
    ):
        raise ValueError("Use matching embedding URL and model, threshold (0,1], limit 1–512")

    def select(path, fmt):
        rows = list(islice(tasks.iter_cases("custom", dataset=path, format=fmt), args.limit))
        return [(r["digest"], r["prompt"]) for r in rows]

    left = select(args.dataset, args.format)
    right = select(args.against, args.against_format) if args.against else []
    records = left + right
    if any(len(text) > 8192 for _, text in records):
        raise ValueError("Compare prompts of at most 8192 characters")
    texts = [x[1] for x in records]
    if args.embedding_url:
        features = _vectors(texts, args)
        distance = task_quality._cosine
    else:
        features = [_terms(s) for s in texts]

        def distance(a, b):
            return len(a & b) / len(a | b)

    pairs = (
        itertools.product(range(len(left)), range(len(left), len(records)))
        if right
        else itertools.combinations(range(len(left)), 2)
    )
    matched = 0
    examples = []
    for i, j in pairs:
        value = distance(features[i], features[j])
        if value >= args.threshold:
            matched += 1
            if len(examples) < 100:
                examples.append(dict(left=records[i][0], right=records[j][0], similarity=value))
    return dict(
        method="embedding_cosine" if args.embedding_url else "character_trigram_jaccard",
        threshold=args.threshold,
        selected=len(left),
        against=len(right),
        matches=matched,
        examples=examples,
        training_exposure_proven=False,
    )


def _save_media(root, n, row, case):
    if case.get("audio"):
        name = f"audio-{n}.wav"
        write(root / name, base64.b64decode(case["audio"], validate=True))
        row["audio"] = name
    if case.get("images"):
        names = []
        for i, url in enumerate(case["images"]):
            prefix, payload = url.split(",", 1)
            fname = f"image-{n}-{i}.{'png' if 'png' in prefix else 'jpg'}"
            write(root / fname, base64.b64decode(payload, validate=True))
            names.append(fname)
        if "image" in row:
            row["image"] = names[0]
        else:
            row["frames" if "frames" in row else "images"] = names


def review(args):
    file = args.dataset.expanduser()
    content = _read(file)
    rows = _records(content)
    cases = list(tasks.Dataset(file))
    if _read(file) != content or len(rows) != len(cases):
        raise ValueError("Dataset changed during review")
    sheet = []
    for case, row in zip(cases, rows, strict=True):
        sheet.append(
            dict(
                id=case["id"],
                digest=case["digest"],
                decision="pending",
                note="",
                prompt=row["prompt"],
                expected=row.get("expected", row.get("answer")),
                explanation=row.get("explanation", ""),
            )
        )
    if args.command == "task-review":
        write(args.out.expanduser(), _lines(sheet))
        return dict(records=len(sheet), sha256=digest(content), out=str(args.out))
    decisions = _unique(_records(_read(args.decisions)), lambda v: v["id"])
    if set(decisions) != {c["id"] for c in cases}:
        raise ValueError("Review sheet does not match the dataset")
    accepted = []
    log = []
    with new_folder(args.out) as root:
        for i, (item, row, case) in enumerate(zip(sheet, rows, cases, strict=True)):
            record = decisions[item["id"]]
            status = record["decision"]
            if (
                set(record) != set(item)
                or record["digest"] != case["digest"]
                or status not in ("accept", "correct", "reject")
                or not isinstance(record["note"], str)
                or len(record["note"]) > 2000
                or (status != "accept" and not record["note"].strip())
            ):
                raise ValueError("Each current item needs a decision with a reason for every change")
            edited = any(
                tasks._json(item[k]) != tasks._json(record[k]) for k in ("prompt", "expected", "explanation")
            )
            if (status == "correct") != edited:
                raise ValueError("Mark as correct only for actual corrections")
            log.append({k: record[k] for k in ("id", "digest", "decision", "note")})
            if status == "reject":
                continue
            if status == "correct":
                row["prompt"] = record["prompt"]
                row.pop("answer", None)
                row["expected"] = record["expected"]
                row.pop("explanation", None)
                if record["explanation"]:
                    row["explanation"] = record["explanation"]
            row.update(id=case["id"], source_type="user_reviewed")
            _save_media(root, i, row, case)
            accepted.append(row)
        path = root / "dataset.jsonl"
        write(path, _lines(accepted))
        checked = tasks.Dataset(path)
        write(root / "review.jsonl", _lines(log))
        return dict(
            dataset=str(path),
            count=len(checked),
            rejected=len(cases) - len(checked),
            sha256=digest(_read(path)),
        )
