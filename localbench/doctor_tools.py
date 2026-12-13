"""Evidence diagnostics and scenario commands. Only 'retest' runs a model."""

from __future__ import annotations

from pathlib import Path

from . import advisor, model_advice

COMMANDS = {
    "performance-doctor",
    "compatibility",
    "shopping",
    "simulate",
    "parameters",
    "retest",
}
RUNTIMES = ("ollama", "llama.cpp", "mlx", "lmstudio")


def register(command):
    for name in sorted(COMMANDS):
        p = command(
            name,
            {
                "performance-doctor": "分析本地测量与可操作的复测建议",
                "compatibility": "模型、框架、上下文与缓存容量矩阵",
                "simulate": "计算假设的权重、KV 和升级余量",
                "shopping": "按自填报价、工作量与现有实测比较 Mac",
                "parameters": "导出已测行的推理参数模板",
                "retest": "独立复测一行配置并核验结果",
            }[name],
        )
        p.add_argument("--language", choices=advisor._LANGUAGES, default="zh")
        if name in ("retest", "parameters"):
            p.add_argument("run_id")
            p.add_argument("--row", type=int, required=True)
            if name == "parameters":
                p.add_argument("--runtime", choices=RUNTIMES, required=True)
                p.add_argument("--out", type=Path)
            else:
                p.add_argument("--model")
                p.add_argument("--url")
                p.add_argument("--dry-run", action="store_true")
                p.add_argument("--max-p95", type=float)
                p.add_argument("--goal", choices=advisor.GOALS, default="throughput")
            continue
        if name != "simulate":
            p.add_argument("--runs")
        if name == "performance-doctor":
            continue
        p.add_argument("--context", type=int, default=8192)
        p.add_argument("--memory", type=int)
        p.add_argument("--slots", type=int, default=1)
        p.add_argument("--workspace", type=float, default=2)
        p.add_argument("--growth", type=float, default=25)
        p.add_argument("--kv", choices=("f16", "q8_0", "q4_0"), default="f16")
        p.add_argument("--model")
        p.add_argument("--runtime", choices=RUNTIMES, default="llama.cpp")
        p.add_argument("--need", choices=tuple(model_advice.NEEDS), default="chat")
        p.add_argument("--size", type=float)
        p.add_argument("--bits", type=int, choices=(4, 6, 8, 16))
        p.add_argument("--layers", type=int)
        p.add_argument("--kv-heads", type=int, default=8)
        p.add_argument("--head-dim", type=int, default=128)
        p.add_argument("--weights-gib", type=float)
        if name == "compatibility":
            p.add_argument(
                "--contexts", default="2048,4096,8192,16384,32768,65536,131072"
            )
        if name == "shopping":
            p.add_argument(
                "--offer", action="append", required=True, help="M4 Pro,48,2399"
            )
            p.add_argument("--budget", type=float, required=True)
            p.add_argument("--currency", default="USD")
            p.add_argument("--trade-in", type=float, default=0)
            for k, v in advisor._DEFAULTS.items():
                if k not in ("purchase", "max_p95"):
                    p.add_argument("--" + k.replace("_", "-"), type=float, default=v)


def handle(args, home):
    from . import advisor_diagnostics, advisor_hardware, advisor_tuning

    if args.command in ("retest", "parameters"):
        if "," in args.run_id:
            raise ValueError("Select one Lab run")
        report = next(advisor._history(home, args.run_id))
        if args.command == "parameters":
            return advisor_tuning.parameters(report, args.row, args.runtime, args.out)
        advisor._prices({"max_p95": args.max_p95})
        return advisor_tuning.retest(
            report,
            args.row,
            home,
            args.model,
            args.url,
            args.goal,
            args.dry_run,
            bound=args.max_p95,
        )
    if args.command == "performance-doctor":
        return advisor_diagnostics.diagnose(home, args.runs, args.language)
    return advisor_hardware.calculate(home, args)
