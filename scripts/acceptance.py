"""Run the design's numbered unittest fixtures and emit a reproducible evidence index.

From the repository root: python -m scripts.acceptance > examples/acceptance.json
Only method IDs and outcome counts leave the test process, never test output.
"""

import contextlib
import hashlib
import inspect
import json
import os
import re
import unittest
from pathlib import Path

from localbench import __version__


ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = {
    "T01": ("整机预算 438 GiB，Metal 建议值与锁定上限均为 384 GiB，需求为 420 或 465.7 GiB。",
            "420 GiB 超建议值列高风险，必须锁定时阻止并列出 36 GiB 缺口。465.7 GiB 超预算，禁止加载。"),
    "T02": ("47 层、32K、双字节 MLA，另在同名配置中改为未知布局。",
            "MLA 缓存约 1.65 GiB。未知布局保留缺项，禁止直接尝试 128K。"),
    "T03": ("缺失目录或分片、自定义代码、云标签、离线状态未知、子清单或引擎变化。",
            "拒绝不完整或无法核实的本地资源，身份变化时停止原计划。"),
    "T04": ("同种子复测，分别注入零命中、前缀命中和缓存计数缺失。",
            "复测题目摘要相同，三类缓存分别统计，未命中汇总只计已核实的零命中。"),
    "T05": ("窗口上限 128000，对照 131072 档；另回放静默截断后答对的请求。",
            "上限不足列不适用，截断列未验证且跳过持续测试，同档两端使用相同截止时间。"),
    "T06": ("45 次正常完成包含一次错答，另有样本不足、尾题、降速、交换增长及保护事件。",
            "稳定性可通过且正确率为 44/45。少于十个有效样本不判通过，尾题单列，超限降速等判失败。"),
    "T07": ("可用量从 100 GiB 降至 6 GiB，另注入 critical、释放失败和归属未知。",
            "一个采样周期内取消并释放，无法核实释放时锁定队列。"),
    "T08": ("思考、正文和结束偏移分别为 100、800、2800 毫秒，独立计数器为 2 秒生成 80 个 token。",
            "跳过思考，正文等待 0.8 秒，整题 2.8 秒，原生生成速度 40 token/s。"),
    "T09": ("墨尔本跨午夜和夏令时重复或缺失的时刻，模拟重复登记、休眠及过期窗口。",
            "同一窗口至多启动一次，过期不补跑，尾题的宽限不超过 60 秒及原期限。"),
    "T10": ("写入计分前后强制退出，中断短测、中文或持续测试，复用无关进程的 PID。",
            "已提交的不重计，质量题不重抽，短测和持续测试重开整轮，归属不符时拒绝清理。"),
    "T11": ("远程 Docker、镜像缺失、隔离参数丢失、输出超限、执行超时与回收身份不符。",
            "拒绝不安全环境，候选程序超限判未通过，设施故障判未完成，只回收核实过的容器。"),
    "T12": ("唯一原文标识、私有路径、归属令牌和含主动内容的字符串，分别测试默认和显式留存。",
            "默认数据库与 WAL 不留原文，导出另需授权，报告移除私有信息并转义 HTML。"),
}


def methods(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from methods(item)
        else:
            yield item


class EvidenceResult(unittest.TestResult):
    """Require a positive success callback, including after class fixture setup."""

    def __init__(self):
        super().__init__()
        self.outcomes = {}

    def addSuccess(self, test):
        self.outcomes[test.id()] = "passed"

    def addSkip(self, test, reason):
        self.outcomes[test.id()] = "skipped"


def collect():
    loader = unittest.TestLoader()
    discovered = loader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))
    cases = {key: dict(input=source, expected=expected, tests={}, sha256={})
             for key, (source, expected) in SCENARIOS.items()}
    selected = unittest.TestSuite()
    for test in methods(discovered):
        match = re.match(r"test_(t\d{2})_", test.id().split(".")[-1])
        if not match or match[1].upper() not in cases:
            continue
        case = cases[match[1].upper()]
        path = Path(inspect.getfile(type(test))).resolve()
        case["sha256"][path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        case["tests"][test.id()] = "failed"
        selected.addTest(test)

    result = EvidenceResult()
    selected.run(result)
    totals = dict(passed=0, failed=0, skipped=0)
    for case in cases.values():
        tests = case["tests"]
        for name in tests:
            tests[name] = result.outcomes.get(name, "failed")
        counts = {key: sum(value == key for value in tests.values()) for key in totals}
        case["actual"] = counts
        case["status"] = ("missing" if not tests else "failed" if counts["failed"] else
                          "partial" if counts["skipped"] else "passed")
        for key in totals:
            totals[key] += counts[key]

    docker = next((v for k, v in cases["T11"]["tests"].items()
                   if k.endswith(".test_t11_local_container_integration")), "missing")
    separate = {
        "T03": "在 Apple Silicon 上分别验证 MLX-LM 和受管 Ollama 的本地模型及离线行为。",
        "T07": "在目标机上记录 32K 验证、压力事件响应和受管资源释放结果。",
        "T08": "在目标机执行 python -m scripts.sampling_overhead，核实 30 对管道采样的中位偏差绝对值低于 1%。",
        "T09": "在目标机连续完成两次独立排程，核对计分和残留进程。",
        "T12": "运行 python scripts/check_report.py examples/studio.html，另核实整个进程树的出站请求和断网行为。",
    }
    if docker != "passed":
        separate["T11"] = "使用 LOCALBENCH_TEST_IMAGE 指定本机已安装的镜像摘要，实测容器限额和回收。"
    failed = bool(loader.errors or not result.wasSuccessful() or totals["failed"]
                  or any(c["status"] == "missing" for c in cases.values()))
    return dict(
        version=__version__, command="python -m scripts.acceptance",
        scope="第 15 节编号测试的自动化证据。实机验收和独立脚本的结果另行保存。",
        status="failed" if failed else "partial" if totals["skipped"] else "passed",
        totals=totals, discovery_errors=len(loader.errors), docker_integration=docker,
        cases=cases, separate_checks=separate,
    )


if __name__ == "__main__":
    with open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        evidence = collect()
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    raise SystemExit(1 if evidence["status"] == "failed" else 0)
