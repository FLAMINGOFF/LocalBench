# Developer tools · 开发工具

[English](#english) · [简体中文](#简体中文)

## English

### Python API

Use the [source installation](../README.md#run-from-source) to import the SDK. End users only need the DMG. A client can target an installed CLI by absolute path. By default it runs the same Python environment in a separate process. Calls never interpolate a shell command.

```python
from pathlib import Path
from localbench.sdk import LocalBench, PublicBoard, BenchError

bench = LocalBench(home=Path.home() / ".localbench-sdk-demo")
print(bench.run("demo", "demo:a", preview=True, repeat=1))
try:
    result = bench.run("demo", ["demo:a", "demo:b"], ["math", "logic"],
                       limit=3, repeat=1, on_event=lambda e: print(e["event"]))
    print(bench.report(result["run"], out="reports", language="en")["rows"][0]["count"])
except BenchError as exc:
    print(exc.returncode, exc.result.get("reason"))
```

`run` accepts one model or a list. Pass `contexts=[2048, 4096]` for a sweep. `history(archived=True)`, `compare(run_a, run_b)`, `resume(run_id)` and `diagnose(run_id)` operate on the configured history. Resume launches inference. Diagnosis needs real measurements. `call("doctor")` and `call("compatibility", "--memory", 64)` expose JSON commands directly. The event callback runs synchronously. Raising from it requests an interruption.

```python
from localbench.sdk import PublicBoard

public = PublicBoard()
print(public.catalog("stats"))
for row in public.entries(backend="gguf"):
    print(row["id"])
```

Public queries contact GitHub. For offline access, pass a downloaded `api/v2` directory to `PublicBoard`. Read `catalog("rankings")`, `detail(result_id)` or `detail(device_id, kind="devices")`. See [API v2](web.md). Check the ranking cohort, power coverage and verification status before interpreting a score.

### Data-only plug-ins

Keep manifests in UTF-8 JSON. Try the bundled [receipt example](../examples/receipt-plugin.json) from the source checkout.

```sh
localbench plugin inspect examples/receipt-plugin.json
localbench plugin install examples/receipt-plugin.json
localbench plugin list
localbench plugin preview receipt@1.0.0 --backend demo --model demo:a
localbench plugin run receipt@1.0.0 --backend demo --model demo:a
```

An installation uses a new directory under `LOCALBENCH_HOME/plugins`. An existing version cannot be overwritten. Pin an independently obtained digest with `--sha256 HEX`. A receipt detects accidental changes to the task file. It cannot prove authorship. Only install manifests from trusted sources. The input limit is 4 MiB and 256 tasks. The schema `localbench.tasks/1` requires `id`, numeric `version` in three components, `license` and `cases`. The supported task rubrics are `exact`, `contains`, `any_of`, `json`, `number` and `unscored`. Executable code, attachments, external files, model settings and network destinations are forbidden in a manifest. Model selection is always a separate step. To remove a plug-in, delete its version directory after completing any active or checkpointed runs.

### Shell and recovery

Load completions in the appropriate shell, using the installed executable on your PATH.

```sh
# bash
source <(localbench completion bash)
# zsh, after compinit
source <(localbench completion zsh)
# fish
localbench completion fish | source
```

`localbench recovery` opens local history read-only and lists checkpoints, unreadable files and unresolved resources. Review the relevant run before choosing `resume` or `lab-resume`. No automatic process termination occurs during inspection. `localbench error-summary` prints aggregate counts for local review. Use `--out NEW_FILE` for an export. For an operator-provided collector, explicitly supply both `--send-to https://your-host/path` and `--confirm DIGEST` from the current preview. Redirects and changed summaries are rejected. The collector can see the network address.

## 简体中文

### Python 接口

SDK 需要[从源码安装](../README.md#从源码运行)，普通客户端用户直接安装 DMG 即可。上面的示例会在独立目录中预览任务、运行双模型演示、接收事件并导出报告。可通过 `LocalBench(executable="/Applications/LocalBench.app/Contents/MacOS/localbench")` 指定已安装的客户端命令行。

`history`、`report`、`compare`、`diagnose` 和 `resume` 分别用于历史、报告、对比、实测诊断与恢复。恢复会重新运行推理。`call` 可以传入返回 JSON 的命令。事件处理函数抛出异常会请求中断运行。失败时查看 `BenchError.returncode` 和 `result`。

`PublicBoard()` 访问 GitHub 公开快照。传入下载的 `api/v2` 目录可以离线查询。`catalog("rankings")` 查看榜单，`entries(backend="gguf")` 按后端分页筛选。`detail` 可查成绩、设备和公开签名资料。解读成绩前请核实比较条件和证据来源。

### 题库插件

使用上面的[示例文件](../examples/receipt-plugin.json)，先 `inspect` 检查，再 `install` 安装。可用 `--sha256` 指定通过可信渠道取得的摘要。`list` 列表、`preview` 预览、`run` 运行。插件目录为 `LOCALBENCH_HOME/plugins`，同版本不覆盖。校验摘要只用于发现变更。删除前请先完成仍依赖该题库的运行。

插件采用 `localbench.tasks/1` 数据格式，必须包含 ID、三段式版本号、许可和题目。上限 4 MiB、256 题。允许精确、包含、任选、JSON、数值和不计分题，拒绝程序、附件、外部文件、模型配置及网络地址配置。模型由用户在运行时选择。

### 补全与恢复

参考上面的示例，在 Bash、Zsh 或 Fish 中加载对应补全。`localbench recovery` 只读检查中断运行、未释放资源和无法读取的历史，不会自动终止进程。确认后用 `resume` 或 `lab-resume` 继续。`error-summary` 只输出汇总计数。可用 `--out` 导出，或明确指定自有 HTTPS 接收地址和当前预览摘要进行一次发送。接收方可见网络地址。
