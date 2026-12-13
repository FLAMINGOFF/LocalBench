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
localbench lab --backend demo --model demo:a --suite prefill --suite decode \
  --input-sizes 256,1024,4096 --output-sizes 32,128 --repeat 3
localbench lab --backend gguf --model /models/target.gguf --suite prefix \
  --input-sizes 512,2048 --output-tokens 16 --repeat 3
localbench lab --backend gguf --model /models/target.gguf --suite math \
  --kv-types f16,q8_0,q4_0 --repeat 5 --pass-k 3 --temperature 0.7
localbench lab --backend openai --model target --suite custom --dataset examples/sample.jsonl \
  --judge-model first --judge-url http://127.0.0.1:8101/v1 \
  --judge-peer second --judge-peer-url http://127.0.0.1:8102/v1 \
  --judge-peer third --judge-peer-url http://127.0.0.1:8103/v1
localbench lab --backend gguf --model /models/target.gguf --suite conversation --repeat 10
localbench lab --backend lmstudio --model my-model --suite stress \
  --auto-concurrency --concurrency 8 --repeat 10 --out reports
localbench lab --backend gguf --model /models/target.gguf --suite decode --power-source ac
localbench lab --backend gguf --model /models/target.gguf --suite decode \
  --power-source battery --power-pair AC_RUN_ID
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
- **Export** — Choose a report language with `--language en`, `zh`, `ja` or `ko`. `--out` writes offline HTML, JSON and UTF-8 CSV. In the Mac app, select a model for a share card or export the report as PNG or PDF. Review the device and model details before sharing.

### Controlled experiments

- **Input and output lengths.** The first sweep above creates five rows. Each prefill row varies input length with a one-token response cap. Decode varies the response cap with a prompt of at most 128 tokens. Selecting `performance` with both lists adds all six combinations. Other tasks retain their original output budget. Check the observed token counts, since a generation can finish before the cap.
- **Prefix reuse.** Each `prefix` pair shares the prompt except for its last character. The managed GGUF server enables caching for these requests. Existing services choose their caching policy. Compare the two first-token times and the replay's cached-token fraction. Missing counters leave reuse unverified. Earlier requests or a service's unrelated traffic can influence either timing.
- **Quality loss.** Include `f16` as a control for a KV sweep. A real comparison requires matching weight digests and evidence of active cache precision. A weight sweep compares against the first eligible model at the same KV setting. Confirm the variants share the same underlying checkpoint. Loss equals baseline minus candidate judged accuracy in percentage points. Only fully graded identical workloads with matching execution dimensions qualify.
- **Coverage and Pass@k.** Coverage is judged attempts divided by all recorded attempts. SWE-bench patch equality is shown separately. Only the [external harness](swe.md) can establish issue resolution. With `--pass-k K --repeat N`, the requested seed increments each round and wraps at 2³¹. Choose a sampling temperature above zero and check that the backend honors seeds. For each case with C passes, the estimate is `1 − choose(N−C,K)/choose(N,K)`. The reported value averages cases equally and requires N distinct, fully graded trials on every case. Demo values illustrate the protocol only.
- **Multiple judges.** Pair up to four additional local models with their loopback URLs in the same order. Each judge receives eligible question, reference and response text independently. A strict majority of all configured judges decides `local_judge` cases. Ties and insufficient votes remain unverified. Other objective grades are unchanged. Invalid votes are excluded from the mean judge score. Confirm that the local servers keep prompts private.

### Tail latency, conversation timing and sustained load

- **Tail latency.** Request duration and time to first visible text each report their own observation count. The median averages the middle two values when needed. Other percentiles use nearest rank. P99 requires at least 100 successful observations for display, and P99.9 requires 1,000. JSON and CSV retain the historical empirical P99 plus `p99_supported` and `p999_supported` flags. A supported percentile can still be noisy. For serial inference, a longer `soak` collects more observations. Long tests use the displayed reservoir sample count for percentiles.
- **Streaming jitter.** The runner timestamps successive nonblank visible text chunks at the client. Jitter is the population standard deviation of at least two gaps within each request. Means across requests describe typical per-request jitter. A chunk can contain several tokens. Buffering, transport, the host and live preview can affect this measurement. Missing streams and inseparable reasoning leave jitter blank.
- **Follow-up turns.** `conversation` sends a prompt of up to 256 target tokens, includes the actual first assistant response in the next request and asks for a continuation. Each repetition starts a fresh history. First and follow-up timings have different input lengths. Managed GGUF and local chat services support this probe. Use `prefix` separately to test cache counters.
- **Automatic concurrency.** Select `stress` or `mixed` with `--auto-concurrency`. Steps double from one and include the exact `--concurrency` ceiling (default four, maximum sixteen). The smallest concurrency reaching peak successful throughput and the lowest reaching 90% of peak are recorded when at least two valid points exist. Paused, unverified, failed and memory-pressure points are excluded. Explicit `--concurrencies` chooses your own steps.
- **Endurance.** Use `--suite soak --repeat 1 --duration 28800` or `86400` for 8 or 24 hours in the foreground. The evidence gate requires real completed work throughout the requested duration, at least two requests and positive completion-token totals per repetition, uninterrupted monitoring at intervals up to 60 seconds, no gaps above twice the interval, no clock drift beyond five seconds, and no pause, error, skip, critical thermal state or detected memory-pressure event. A failed gate lists reasons while preserving results. A passing gate covers this run only.
- **Judge reliability.** For multiple judges, exact ratings (0, 0.5, 1) produce unanimous and pairwise agreement. Fleiss’ κ requires at least two complete panels of equal size with a nondegenerate rating distribution. These statistics describe agreement between judges, including shared mistakes.

### Run controls and private records

Supply `--control-file PATH` to `lab` or `lab-resume` and atomically replace that user-owned file with `pause`, `resume` or `skip`. Use a new path in a private directory for every run. The runner consumes each update once at a case, round or sustained-request boundary. A skip marks the pending unit unverified. Pause can keep models resident and sensors running, so avoid pauses during comparative timing or energy measurements.

Raw answers stay out of normal reports and checkpoints. **Opting into `--retain-cases` writes sensitive plain text** to `$LOCALBENCH_HOME/reviews/RUN_ID.jsonl` (default home `~/.localbench`). Each owner-only record includes the prompt, reference, final response, any tool calls and reference notes, row number, seed and grade. Media attachments are omitted. Retention is disabled on resume. Protect this file and keep it out of shared exports. Use `--language en|zh|ja|ko` for HTML interface labels. Saved model names and original failure messages retain their source language.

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

### 控制变量实验

- **输入和输出长度**　上方预填充与解码示例会产生五行。预填充逐档改变输入长度，输出上限固定为 1 个 token。解码使用不超过 128 个 token 的短提示，逐档改变生成上限。同时选中 `performance` 可再测试输入和输出的六种组合。其他任务仍使用原先的生成预算。模型可能提前结束，请核对实际 token 数。
- **前缀复用**　每组 `prefix` 的两条请求仅末字符不同。受管 GGUF 会为这对请求启用缓存，已有服务按自身策略处理。对照两次首字耗时，以及第二次命中的 token 占比。缺少缓存计数时标记为未核实。先前请求和其他用户的流量均可能影响结果。
- **量化损失**　KV 扫描请包含 `f16` 对照组。真实测试要求权重摘要相同且两种缓存精度都有生效证据。权重量化扫描以相同 KV 设置下首个合格模型为基线，请另行确认它们来自同一原始权重。损失以百分点表示，等于基线正确率减去候选正确率。只有全部可判定、题集一致、运行维度匹配的数据才参与计算。
- **覆盖率与 Pass@k**　覆盖率为已判定次数占所有记录次数的比例。SWE-bench 仅单列补丁参考匹配率，问题是否解决须由[外部评测器](swe.md)判定。指定 `--pass-k K --repeat N` 后，每轮请求的种子加一，达到 2³¹ 后回绕。建议使用正温度，并核实后端支持种子。单题通过 C 次时，估计值为 `1 − choose(N−C,K)/choose(N,K)`。所有题都须完成 N 次不同种子且可判定的尝试，再按题等权求平均。演示模式仅用于展示流程。
- **多裁判**　最多可添加四个本地裁判，按顺序分别传入模型和回环地址。每位裁判独立接收适用题目的问题、参考文本和回答。`local_judge` 题须获全部配置裁判的严格多数票，平票或票数不足时标记为未核实。其他客观题保留原判，无效票不参与裁判均分。请确认本地服务对这些文本的隐私处理符合要求。

### 尾延迟、续聊与长稳测试

- **尾延迟**　请求总耗时与首段可见文本等待时间分别统计样本数。偶数样本的中位数取中间两项平均，其余分位数按向上取整的秩选取。报告展示 P99 至少需要 100 次有效观测，P99.9 需要 1,000 次。JSON 和 CSV 为兼容保留原始经验 P99，同时标记 `p99_supported` 和 `p999_supported`。满足门槛仍可能存在波动。串行推理可用较长的 `soak` 获取更多观测，长测的分位数基于保留的蓄水池样本。
- **流式抖动**　客户端对相邻非空白正文分片打时间戳。每次请求至少有两个间隔才计算间隔的总体标准差，再按请求汇总。一个分片可能包含多个 token，缓冲、传输、宿主活动和实时预览都可能影响读数。没有流或无法分离思考文本时留空。
- **首轮与续聊**　`conversation` 首轮输入目标最多为 256 个 token，第二轮带上实际回答继续请求。每次重复重建对话历史，两轮的输入量不同。此测试支持受管 GGUF 和本机对话服务。核实前缀缓存请另选 `prefix`。
- **自动并发**　选择 `stress` 或 `mixed` 并指定 `--auto-concurrency`。从 1 开始按倍数增长，最后一档达到 `--concurrency` 上限，默认为 4，最高为 16。至少两个有效档位时，分别列出达到峰值及达到峰值 90% 的最低并发数。暂停、未核实、失败和出现内存压力的档位不参与选择。手动自定档位请改用 `--concurrencies`。
- **长稳验证**　指定 `--suite soak --repeat 1 --duration 28800` 或 `86400` 在前台运行 8 或 24 小时。要求真实工作覆盖指定时长，每轮至少两次请求、有正数输出 token 计数、采样周期不超过 60 秒、采样间隙不超过两倍周期、时钟偏差不超过 5 秒。暂停、错误、跳过、严重热状态或内存压力事件都会影响核实。未通过验证时保留结果与原因。结论仅适用于本轮负载。
- **裁判一致性**　按 0、0.5、1 的原始评分计算全体一致率与两两一致率。Fleiss κ 需要至少两组人数相同、投票完整且评分有差异的数据。高度一致仍可能包含共同错误。

### 控制运行与私密记录

对 `lab` 或 `lab-resume` 传入 `--control-file PATH`，在私有目录下为每次运行分配独立路径。用内容为 `pause`、`resume` 或 `skip` 的当前用户文件原子替换该路径。每次更新只在题目、轮次或持续请求的边界处理一次。跳过的单元会标记为未核实。暂停时模型和传感器可能仍在运行，测速和能耗对比时建议避免暂停。

常规报告和检查点不保存回答原文。**主动开启 `--retain-cases` 会将敏感文本以明文写入** `$LOCALBENCH_HOME/reviews/RUN_ID.jsonl`，默认主目录为 `~/.localbench`。仅当前用户可读写，包含题目、参考答案、最后一次回答、工具调用、参考说明、行号、种子与判定，不保存媒体附件。恢复运行时不会自动继续记录。请妥善保管，分享时排除此文件。HTML 界面可用 `--language en|zh|ja|ko` 选择语言，模型名与原始故障描述保留原文。
