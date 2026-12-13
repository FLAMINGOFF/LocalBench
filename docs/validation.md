# 可复算证据与验收范围

## 本地检查

在仓库根目录安装命令行后执行。

```sh
python -m unittest discover -v
python -m scripts.acceptance
python -m scripts.replay --check
python -m scripts.replay --json /tmp/localbench-demo.json
python -m scripts.sampling_overhead
```

[编号用例记录](../examples/acceptance.json)列出 T01 至 T12 的输入、断言、用例名和测试文件摘要，只统计名称带编号的用例。完整单元测试还覆盖命令行、清单校验、配置绑定、预设和复测。[采样开销记录](../examples/sampling-linux.json)来自 Linux 合成管道和真实 SQLite 写入，保留 30 对原始纳秒值。环境负载会影响配对结果。

以下浏览器检查使用开发依赖 Playwright 和本机 Chromium。若没有 Chromium，可先在开发环境运行 `python -m playwright install chromium` 并省略 `--chromium`。检查直接把同一份 HTML 交给浏览器渲染，分别设置联网和断网，验证无脚本元素、无页面请求且两种宽度均无页面溢出。

```sh
python -m pip install playwright
python scripts/check_report.py examples/studio.html --chromium /usr/bin/chromium
```

为单个合成计划指定 `--fault` 可独立重放故障。示例中的两次调用应分别得到未验证的检索档和无持续测试成绩。

```sh
localbench plan --a demo:a --preset studio --contexts 32768 --fault truncate --out plan-fault.json
localbench run plan-fault.json
```

| 注入值 | 应观察到的结果 |
| --- | --- |
| `over-budget` | 预算不足，没有请求派发 |
| `critical` / `leak` | 触发停止 / 未确认释放，禁止继续派题 |
| `cache` | 短测分为零命中、有命中、未知 |
| `ceiling` / `truncate` | 128K 不适用 / 读入未验证，即使找回目标也不能放行 |
| `short-soak` | 32K 的有效速度样本不足，稳定性未验证 |
| `disconnect` / `timeout` | 断流保留中断记录 / 超时计未通过，另列原因 |

## CLI v2 和 SQLite

`plan` 返回带 SHA-256 摘要的快照。摘要用于检查意外变动，不能证明来源可信。只运行自己生成和复核过的清单。每个配置锁定本地入口、文件和模板摘要、版本、缓存策略、题库、种子、生成预算和时限。报告生成读取已提交的快照与证据，无需模型驻留。

`run`、`schedule`、`resume` 和 `repeat` 使用 `--json` 时，标准输出每行一个 JSON 对象，错误诊断写入标准错误。例为节选。

```json
{"v":2,"run":"r01","session":"s1","seq":12,"event":"first_text","config":"A","phase":"short","case":"short-03","context":8192,"round":1,"ns":4800000000,"ms":800}
```

- `seq` 在一次运行内递增。`ns` 是会话单调时钟偏移，不能跨会话相减。`first_text.ms` 为该请求开始至首次非空正文的毫秒数。
- `dispatch` 在调用模型前写入。`result` 和得分同一事务提交。Python 题先记 `pending`，模型释放并完成隔离判题后提交最终状态。题键由运行、配置、阶段、上下文、题号和轮次组成。
- `preflight` 记录运行时重新计算的预算、分阶段峰值和原因。内存和磁盘以字节记录。运行时 `resource_warning` 停止新派题，`resource_gap` 和 `resource_emergency` 中止当前阶段。`release_failed` 禁止继续派题。
- `soak_start` 和 `soak_end` 记录窗口。只有 `in_window=true` 且正常结束的请求计入完成量。稳定性按同缓存状态的首末各五次输入速度计算，正确率独立统计。
- `session_end` 给出状态和原因。暴力中断时可能缺失，后续恢复依据数据库事务判定。SQLite 使用 WAL、FULL 同步与 fullfsync。后者的系统级行为依赖平台。
- JSON 报告保留每题开始、首段正文、结束的偏移和后端原始计数器。MLX 的峰值与 Ollama 驻留快照分开保存。报告不把未知缓存当成零命中，也不把流块数当成 token 数。

## 仍需实机完成的发布检查

1. 在目标 Mac 上构建[原生客户端](../macOS/README.md)，运行 XCTest 和 CLI 集成测试。检查 `doctor`、Metal 建议值、内存压力订阅、锁定限制及采样缺口。
2. 分别选用已安装的小型 MLX-LM 和 Ollama 模型完成 quick 和复测。记录版本、摘要、引擎、模板、真实计数器。联网观察完整进程树的出站请求，再断网验证。对比 30 对真实请求的测量开销。
3. 在 M5 Ultra 512 GB 上先验证 8K，再做至少一套 32K 检索和 30 分钟持续测试。保存基线、各阶段峰值、尾题、交换增长及复核记录。禁止用合成示例证明实际容量。
4. 使用可控信号演练压力预警、紧急释放、进程退出和中断恢复。避免实际耗尽内存。核实未误杀共享服务，连续两次独立排程均无遗留进程和重复成绩。
5. 在具有 cgroup 限额的本机 Linux Docker 环境选用已安装的可信 Python 镜像，设置 `LOCALBENCH_TEST_IMAGE` 为完整摘要，再运行 `python -m unittest tests.test_judge -v`。未设置镜像时会明确跳过容器集成测试。

真实发布证据与合成回放分开保留。发现错误放行、泄露原文、判题计分或资源释放异常时，先修复并重做对应测试。
