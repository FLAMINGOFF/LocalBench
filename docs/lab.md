# Benchmark Lab · 评测实验室

[English](#english) · [简体中文](#简体中文) · [Backend matrix / 后端](endpoints.md) · [Tasks / 题库](tasks.md) · [Leaderboard / 排行榜](community.md) · [Telemetry / 遥测](telemetry.md) · [KV & retrieval / 缓存与检索](experiments.md) · [Hardware / 硬件库](insights.md)

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench lab --backend demo --model demo:a --model demo:b --suite performance \
  --suite stress --repeat 5 --warmup 1 --concurrency 4 --out reports
localbench lab --backend demo --model demo:a --suite math --suite logic --suite code \
  --suite long --suite vision --suite tools --suite agent --suite custom \
  --dataset examples/sample.jsonl --repeat 2
localbench lab-models --backend lmstudio
localbench lab --backend lmstudio --model my-model --suite performance --repeat 10 \
  --input-tokens 512 --output-tokens 128 --context 8192 --seed 42 --json
localbench lab-history
localbench lab-show RUN_ID --out reports --language en
localbench lab-resume INTERRUPTED_RUN_ID
localbench lab --backend demo --model demo:a --suite performance --suite stress \
  --contexts 1024,2048,4096 --concurrencies 1,2,4,8 --repeat 3 --out reports
localbench lab --backend gguf --model /models/target.gguf --suite startup --repeat 3
localbench lab --backend gguf --model /models/target.gguf --suite soak --duration 1800 --repeat 1
localbench lab-discover --json
localbench lab --backend gguf --model /models/target.gguf --auto-runtime --suite performance
localbench lab --backend mlx --model /models/target-4bit --peer gguf=/models/target-Q4_K_M.gguf
localbench insights --language en --json
```

## English

Run the JSONL example from the repository root. Replace `my-model` with a local server's model ID and `RUN_ID` with the history key. In the app, **评测实验室** opens the same runner. The synthetic demo uses scripted timing and grader inputs without communicating with a model.

- **Batching** — Add up to 64 models on one backend. Each model runs all selected suites before the next model starts. Use `stress` or `mixed` for concurrency sweeps. See [workspace controls](workspace.md) for workload previews. Managed workers are released between models. A pre-existing server owns its weights, memory budget, caching and unloading. It may serve other clients or route requests elsewhere.
- **Quantizations** — Select a named variant such as `Example-8B-Q4_K_M.gguf` and use `--quant-sweep`. The scan checks sibling GGUF files, MLX folders or known model IDs for precision suffixes like Q8_0, 4bit or FP16. Keep parameter size, family and revision in the name. Matching names cannot establish identical training or templates. Review the identities, actual token counts and workload digests. Use the classic quantization plan for stricter identity checks.
- **Performance** — The runner varies the input by seed, round and slot. The tokenizer, where available, fits the prompt plus template to the target. Otherwise input size is approximate. `--output-tokens` caps generation and models may stop early. `performance` and `stress` exclude warm-up waves. TTFT measures client time to first nonblank text. Native or server token rates and estimates from visible streaming time have different semantics. Missing measurements stay missing. Throughput divides completed output tokens by measured wall time for each wave. P50/P95 use successful request durations. Check error rates separately.
- **Statistics** — Each round contributes one mean per metric. Error and accuracy rates use attempted and judged cases respectively. The 95% percentile interval uses 2,000 deterministic bootstrap resamples of the available round means. Fewer than two rounds give no interval. Short runs, autocorrelation, cache effects and thermal drift limit interpretation. These intervals describe run-to-run variability on the selected cases.
- **Storage** — The Lab stores results in `~/.localbench/lab.sqlite3` under `LOCALBENCH_HOME` if supplied. `--json` streams start, progress and end events. `lab-show` reads the saved report, including case IDs, hashes, verdicts, model details and per-request measurements. Reports omit question bodies, images and raw replies. Review names and metadata before sharing. Use `lab-resume` on an interrupted or failed session marked `resumable` by `lab-history --json`. Completed rows are retained. Unfinished rows restart with the original run ID and frozen plan. Keep the same app version, chip, memory, and dataset, including any images. Private checkpoint data includes local paths. A service can change the model behind the same ID. Confirm its configuration before resuming. Scheduled starts remain available for classic runs.
- **Hardware limits** — With incomplete capacity evidence, managed runs allow eligible supervised checks up to 8,192 tokens per slot. The requested context for a pre-existing service is a workload setting. The service must already support that context. Read [capacity rules](capacity.md) and [long-task verification](tasks.md#long-context-evidence) before interpreting a tier.

### Reading the curves

- **Context** — Use `--contexts` for up to 16 tiers from 1,024 to 131,072. Speed tests target the requested window less the generation cap and 32 tokens for overhead. The runner leaves another 10% where a service has no reliable tokenizer. Check actual token counts. Short reasoning tasks keep their original questions at each tier.
- **Load and sustained speed** — `startup` starts a fresh managed session for each repetition. Cold time includes capacity checks, model load and one response. Warm time uses the same prompt again and may benefit from caching. This does not flush the macOS file cache. `soak` sends serial requests for at least `--duration` seconds per round, finishing the last request. At five or more measured speeds it compares the first and last fifths. Positive decline indicates slowing. Check [sensor coverage](telemetry.md) before attributing changes to heat.
- **Concurrency** — `stress` measures a wave at every requested width from 1 to 16. The knee is the smallest tested width reaching 90% of peak error-free throughput, with at least two valid widths. A missing point signals insufficient evidence. Inspect tail latency before choosing a limit.
- **Frameworks** — `--auto-runtime` checks known directories and default loopback services for names in the same model family. It may contact local servers and send them your selected workloads. Auto-discovered endpoints receive no API key. Use `--peer BACKEND=MODEL` for explicit mappings, and `--peer-url BACKEND=URL` for one alternate loopback address per backend. Confirm the weights and templates. Charts show raw measurements. Deltas require matching workloads and, for timing comparisons, matching observed token counts. Limit a plan to 512 rows. Demos are separate from real inference.
- **Export** — Choose a report language with `--language en` or `--language zh`. `--out` writes offline HTML, JSON and UTF-8 CSV. In the Mac app, select a model for a share card or export the report as PNG or PDF. Review the device and model details before sharing.

## 简体中文

JSONL 示例从仓库根目录运行。请将 `my-model` 替换为服务返回的模型 ID，将 `RUN_ID` 替换为历史中的运行编号。客户端的**评测实验室**使用相同的执行程序。合成演示采用预设的时间和判题输入，不调用模型。

- **批量队列**　同一后端最多添加 64 个模型。当前模型完成所有选定任务后才切到下一个模型，用 `stress` 或 `mixed` 扫描并发档位。[工作区指南](workspace.md)提供工作量预览示例。受管进程在换模型时释放。已有服务自行管理显存、缓存和卸载，也可能同时为其他客户端服务或转发请求。
- **多量化对比**　选择名称含量化信息的模型，如 `Example-8B-Q4_K_M.gguf`，再加 `--quant-sweep`。自动发现会匹配同目录的 GGUF、MLX 文件夹或已知模型 ID 中的 Q8_0、4bit、FP16 等标识。名称中应保留模型家族、参数规模和修订版本。名称相近不能证明训练版本和模板一致。请核对身份、实际 token 数和任务摘要，严格对照可选经典量化计划。
- **性能与并发**　按种子、轮次和并发槽生成不同输入。能调用分词器时，按套用模板后的长度拟合目标，否则输入长度为近似值。`--output-tokens` 是上限，模型可能提前结束。测速与压力测试剔除预热轮。TTFT 统计客户端到首段非空正文的等待。原生、服务端速率与按可见流时间估算的速率口径有别，缺失指标留空。每轮吞吐量为成功请求生成的 token 总数除以整轮耗时，P50/P95 统计成功请求延迟，请同时参考错误率。
- **统计区间**　每轮每个指标贡献一个均值。错误率以尝试数为分母，正确率以可判定数为分母。对有效轮均值做 2,000 次固定种子的有放回重采样，取 95% 百分位区间。少于两轮不显示区间。区间只描述所选题目上的轮间波动，轮数过少、缓存、温度变化和轮间相关性都会影响解读。
- **历史与隐私**　默认保存在 `~/.localbench/lab.sqlite3`，可用 `LOCALBENCH_HOME` 更换目录。`--json` 逐行输出开始、进度和结束事件。`lab-show` 可读取题号、摘要、判定、模型信息和单次请求指标。报告不包含题面、图片和回答原文，分享前仍需检查名称和元数据。评测中断或失败后，可通过 `lab-history --json` 找到标为 `resumable` 的记录。使用 `lab-resume` 保留已经完成的整行，按原编号及原计划重跑未完成的行。请保持应用版本、芯片、内存、题库和图片一致。本机恢复记录包含原始文件路径。已有服务可能替换同名模型，恢复前请核对服务设置。经典测试仍支持排程。
- **硬件边界**　容量证据不全时，受管模型仅允许符合条件、有人值守的每槽最高 8,192 token 测试。已有服务需自行配置足够的上下文。解释长文成绩前请查看[容量规则](capacity.md)及[长度验证说明](tasks.md#简体中文)。

### 解读曲线

- **上下文长度**　用 `--contexts` 指定最多 16 档，每档 1,024 至 131,072。测速目标输入量为窗口减去生成上限，再预留 32 个 token。无法可靠计数的兼容服务会再预留约 10%。请核对实际 token 数。短题仍使用原题面。
- **启动与持续性能**　`startup` 每轮新建受管会话。冷启动耗时包含容量预检、加载和第一次回答，热启动使用同一输入再次请求，可能命中缓存。测试不会清除 macOS 文件缓存。`soak` 在每轮 `--duration` 秒内连续串行请求，最后一次请求会执行完。至少取得 5 个速率样本后，对比开头与末尾各五分之一，衰减为正表示变慢。请结合[遥测证据](telemetry.md)判断是否与发热有关。
- **并发拐点**　`stress` 可扫描 1 至 16 路。至少有两档无错误数据时，选取达到无错峰值吞吐量 90% 的最小实测并发数。证据不足时曲线保留空缺，选用并发上限时也要参考高分位延迟。
- **跨框架**　`--auto-runtime` 按模型家族名检查默认目录和回环服务，可能将选定任务发送给这些本机服务。自动发现的服务不接收 API 密钥。也可用 `--peer BACKEND=MODEL` 显式配对，每个对照框架可用一次 `--peer-url BACKEND=URL` 指定地址。请核对权重与模板。曲线展示原始读数，差值需要任务一致，测速还要求实际输入输出 token 数相符。单个计划最多 512 行。合成回放不能与真实推理混跑。
- **导出**　`--language en` 或 `--language zh` 选择语言，`--out` 同时生成离线 HTML、JSON 和 UTF-8 CSV。Mac 客户端还能为选定模型生成分享卡或导出 PNG、PDF 报告。分享前请检查设备和模型信息。
