"""Rebuild the tracked dual-column report without any model, network or wall time."""
import argparse
import json
from contextlib import closing
from pathlib import Path

from localbench import engine, planning, report, simulation
from localbench.storage import Store


def build():
    plan = planning.make_plan("demo:a", "demo:b", preset="studio", seed=42, python=True,
                              mode="quantization")
    with closing(Store(":memory:")) as store:
        run = store.create(plan, plan["baseline"])
        runner = engine.Runner(store, run, lambda event: None, clock=simulation.Clock())
        runner.session = "replay-session"
        if runner.execute() != "complete":
            raise RuntimeError("模拟运行未完成")
        data = store.data(run)
    # Remove the ephemeral database key. The replay label cannot resolve to a real run.
    for item in [data, *data["events"]]:
        item["run"] = "synthetic-studio-v2"
    data["created"] = None
    result = report.build(data)
    assert result == report.build(data)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    result = build()
    if args.json:
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    out = Path("examples/studio.html")
    html = report.html(result)
    if args.check:
        if out.read_text(encoding="utf8") != html:
            raise SystemExit("运行 python -m scripts.replay 后检查示例差异")
    else:
        out.write_text(html, encoding="utf8")
    print(out)
