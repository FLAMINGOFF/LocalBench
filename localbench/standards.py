"""Local command router for harness exchange and private task curation."""

from __future__ import annotations

import csv
from pathlib import Path

from . import task_daily, task_harness, tasks

COMMANDS = (
    "standards",
    "standard-export",
    "standard-import",
    "task-pack",
    "task-score",
    "task-compare",
    "task-review",
    "task-review-apply",
)


def register(command):
    catalog = command("standards", "列出本地基准桥接协议及独立评测命令计划")
    catalog.add_argument("--format", choices=task_harness.STANDARDS)
    export = command("standard-export", "导出独立评测所需数据和版本清单，不运行外部命令")
    export.add_argument("--format", choices=task_harness.STANDARDS, required=True)
    export.add_argument("--dataset", type=Path, required=True)
    export.add_argument("--revision", required=True, help="本地数据和评测器版本标签")
    export.add_argument("--split")
    export.add_argument("--task", help="指定子任务或数据集版本")
    export.add_argument("--limit", type=int)
    export.add_argument("--out", type=Path, required=True)
    imp = command("standard-import", "核对独立评测结果及原始桥接清单")
    imp.add_argument("bundle", type=Path)
    imp.add_argument("--manifest-sha256")
    imp.add_argument("--report", type=Path, required=True)
    imp.add_argument("--normalized", action="store_true")
    imp.add_argument("--out", type=Path)
    pack = command("task-pack", "生成日常工作题库或新鲜的隐藏答案题组")
    pack.add_argument("kind", choices=("daily", "authored", "concealed"))
    pack.add_argument("--category", choices=task_daily.CATEGORIES, action="append")
    pack.add_argument("--limit", type=int)
    pack.add_argument("--seed", type=int)
    pack.add_argument("--out", type=Path, required=True)
    score = command("task-score", "用离线答案核对未标注的留出题回答")
    score.add_argument("bundle", type=Path)
    for sub in (export, score):
        group = sub.add_mutually_exclusive_group(required=sub is score)
        group.add_argument("--run")
        group.add_argument("--responses", type=Path)
        sub.add_argument("--model")
        sub.add_argument("--repeat", type=int, default=1)
    compare = command("task-compare", "检查题面重叠，可选本机向量端点计算语义相似度")
    compare.add_argument("dataset", type=Path)
    compare.add_argument("--against", type=Path)
    compare.add_argument("--format", choices=tasks.FORMATS, default="jsonl")
    compare.add_argument("--against-format", choices=tasks.FORMATS, default="jsonl")
    compare.add_argument("--embedding-url")
    compare.add_argument("--embedding-model")
    compare.add_argument("--threshold", type=float, default=0.85)
    compare.add_argument("--limit", type=int, default=256)
    for name in ("task-review", "task-review-apply"):
        review = command(name, "生成或应用本地题库复核表，保留原题库")
        review.add_argument("dataset", type=Path)
        if name.endswith("-apply"):
            review.add_argument("--decisions", type=Path, required=True)
        review.add_argument("--out", type=Path, required=True)


def handle(args, home):
    from . import task_curation

    if args.command == "standards":
        return dict(
            standards=[
                task_harness.profile(fmt)
                for fmt in task_harness.STANDARDS
                if not args.format or fmt == args.format
            ]
        )
    handlers = {
        "standard-export": lambda: task_harness.export(args, home),
        "standard-import": lambda: task_harness.import_result(args),
        "task-pack": lambda: task_daily.pack(args),
        "task-score": lambda: task_curation.score(args, home),
        "task-compare": lambda: task_curation.compare(args),
        "task-review": lambda: task_curation.review(args),
        "task-review-apply": lambda: task_curation.review(args),
    }
    try:
        return handlers[args.command]()
    except (
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        RecursionError,
        UnicodeError,
        OverflowError,
        csv.Error,
    ) as exc:
        raise ValueError("Invalid local benchmark record or mismatched protocol") from exc
