# Hardware insights · 硬件库与选型建议

[English](#english) · [简体中文](#简体中文)

## English

```sh
localbench insights --language en --json
```

This command runs offline. It reads your Mac's current memory, Lab history, the existing [community cache](community.md) and an optional reviewed bundle. It does not discover services, load models or sync with GitHub. M1 through M5 are available as filters. A later Apple M-series chip appears when the device or an imported record identifies it. An empty filter means there are no measurements for that family.

### Find comparable measurements

A record describes one completed performance row. Filter by chip, memory in GiB, backend, model and quantization. **Local** measurements come from your real Lab runs. **Self-reported** rows come from the community, including offline imports. **Verified** means the record is in a reviewed bundle whose digest was explicitly trusted. These three sources are never averaged together. When the same community entry appears in a trusted review, its reviewed copy takes precedence in Insights.

- Local records require a complete run, a successful performance row and measurements for every repetition. API-only results have unknown server hardware. They do not inform chip comparisons or hardware recommendations.
- Trends require two local runs on matching hardware with the same workload, measurement method and known configuration details. Changing the model digest, engine, template, tokenizer, KV configuration or draft creates a separate series. The change is the percentage difference in mean generation speed from the first to the latest observation.
- Chip comparisons show the median of per-run means, split by chip and memory, plus the number of records. At least two distinct chips must match on source and performance cohort. Different memory configurations, cooling and system load can still influence the result.
- Legacy community entries, missing token counts and client-side speed estimates remain visible without ranks. The board uses strict [cohort rules](community.md). Matching labels alone cannot prove equal weights.

A local model with a private or unrecognized name and a valid weight fingerprint appears as `local-` plus a short hash. Its full fingerprint still separates trends. A public submission retains `other` and remains unranked. Missing weight evidence, engine version or binary digest, and unknown quantization preclude comparisons.

### Read the recommendations

```sh
localbench insights --need coding --context 16384 --upgrade-cost 1200 --language en --json
```

Choose `chat`, `writing`, `coding`, `reasoning`, `long`, `vision`, `rag` or `agent` and a context between 1,024 and 131,072 tokens. Each use case suggests relevant tests. In a combined local run a matching performance row can show passes and judged cases for the same model, weights and variant. Speed alone leaves capability unverified. Check the model and backend support vision, embeddings or tools before choosing these tasks.


The first suggestions are configurations to retest on matching chips, memory and context. Local history comes first, followed by reviewed matches and self-reports. Speeds are tied to those observations. The app does not predict a new machine's speed.

With no measurements, the app still estimates weight sizes. For example, 8B Q8 for conversation, 32B Q4 for coding and 70B Q4 for reasoning are starting points for tests. The categories do not imply measured quality. Size in GiB is parameter count × bits ÷ 8 ÷ 1,073,741,824. For sizing, add an illustrative F16 KV cache of 2 × layers × 8 heads × 128 dimensions × 2 bytes × context. The examples assume 24, 28, 32, 40, 64, 80 and 96 layers for 1.5B, 3B, 8B, 14B, 32B, 70B and 120B respectively. Actual model layouts vary. Quantization metadata, mixed precision, workspaces and conversion copies add uncertainty. A missing cache estimate for an observed model stays unknown.

The current budget uses one available-memory reading minus the [default system reserve](capacity.md). If the reading is missing, physical memory minus reserve can only rule out oversized estimates. Memory warnings or a size exceeding the budget block the suggestion. Estimated weights plus illustrative KV below 90% of the budget are candidates for preflight. The remainder have unknown headroom. An observed result only establishes that a previous run completed. Always preflight the actual files and intended context.

### Compare an upgrade

Supply an optional positive net upgrade price in your preferred currency. The calculator needs matching measurements for your current chip and RAM and another configuration from the same source, with the same workload, model, runtime and selected context. It compares median generation speeds and physical RAM. Efficiency compares medians of tokens per joule only when every reading has full coverage and matching power source. Cost per additional token/s divides the supplied price by the positive difference between median speeds. No positive gain or no price leaves cost blank. A blank comparison means there is no matching pair.

### Automatic tuning

In the Mac app, select your backend and models in Lab, open **Toolbox → Optimization**, choose a workload and click **Prepare sweep**. This resets other draft settings, including judges and live preview. Review the plan before starting. After completion, return here and select **Current report**. Use **Refresh** to recompute recommendations after changing the workload or P95 limit.

```sh
localbench optimize --backend demo --model demo:a --need coding --dry-run --language en
localbench optimize --backend demo --model demo:a --need coding --max-p95 5 --language en --json
localbench advisor --runs RUN_ID --need coding --language en --json
```

Replace `RUN_ID` with a Lab ID from `localbench lab-history`. The demo exercises the interface without measuring hardware. Real runs require installed weights or a trusted loopback service. The next example loads a local model. Substitute your actual file, preview with `--dry-run` and supervise the test.

```sh
localbench optimize --backend gguf --model "$HOME/Models/target.gguf" \
  --contexts 2048,4096,8192 --batches 1,2,4 --concurrencies 1,2,4 \
  --need coding --repeat 3 --max-p95 12 --language en --json
```

- `optimize` runs Lab performance, stress and one selected skill test. The default three contexts, three batches and three concurrency levels produce 21 rows per fully supported model, including the three skill rows. Managed MLX and Ollama run serially, so only context and skill tests apply. Vision and agent tasks need suitable backends. Use repeated `--model` flags for a queue. The normal Lab safeguards, checkpointing and history apply.
- Batch and concurrency each select the highest observed aggregate output tokens/s among complete tested levels satisfying the optional P95 end-to-end latency limit in seconds. They use separate experiments. Text batches are concurrent requests and expose no GPU scheduling information. Context chooses the largest completed tier within the same limit at each batch size. Longer windows use longer inputs. An unbounded sweep reports the largest observed tier, with no guarantee of maximum capacity or equal quality.
- Recommendations require at least two distinct completed settings and reported measurements. Invalid or missing timing evidence and unverified rows can leave a section empty. A winner applies only to the recorded workload. The tool never changes system limits or production settings.
- `advisor` reads the latest 64 completed real Lab runs, including archived history, without launching models. Use `--runs RUN_A,RUN_B` to select up to 64 IDs. Synthetic runs require explicit selection and cannot be combined with real ones. Results include local model labels and run IDs. Review them before sharing.
- The workload tab uses the listed `--need` to select relevant scored suites. Each distinct question has equal weight after averaging repeats. A star marks the highest observed accuracy, including ties, among at least two configurations tested on matching questions and settings. This descriptive result does not establish a statistically significant advantage or general model quality.

### Precision and version history

Add `--quant-sweep` for matching quantization names or `--kv-types f16,q8_0,q4_0` for managed GGUF cache comparisons. In **Weights & KV**, the highest available bit width is the baseline. Compare generation speed, first-text latency and accuracy by suite. Storage savings use reported weight bytes or estimated KV allocations. Only verified cache settings with matching weights qualify for a KV comparison. Weight comparisons use the same family name after stripping precision markers. Different artifacts may also differ in training or conversion.

**AI time machine** compares successive matching observations that differ in one recorded dimension, such as the OS, runtime, model revision under the same name or LocalBench version. Multiple changes do not support single-factor attribution. Model and runtime fingerprints, chip and memory, context, sampling, cache policy, task fingerprints and settings constrain the comparisons. Only identified managed runs qualify. Timing also requires aligned wave slots, reported token counts, matching cache-hit evidence and timing source. A different load, cooling state or background process can still explain a change.

The two-sided paired sign test uses one mean per distinct prompt wave for timing or per question for accuracy. The table shows increases, decreases, ties, raw `p` and Holm-adjusted `p` across all paired tests in the request. Ties are excluded from the test. Fewer than two nonzero differences leave `p` blank. A regression requires adjusted `p` ≤ 0.05 and matching direction, plus a speed decline or latency increase of at least 10%, or an accuracy drop of at least 5 percentage points. A large change without that evidence prompts a retest. Small repeated samples and related questions can limit inference. Check the raw counts before drawing conclusions.

### Electricity and API costs

```sh
localbench advisor --tokens-per-day 100000 --input-share 0.75 \
  --electricity 0.30 --api-input 2 --api-output 8 --purchase 1200 \
  --watts 60 --tps 30 --language en --json
```

Prices are examples in one currency. Enter your own daily combined input and output tokens, input share in [0, 1), price per kWh, API input and output prices per million and incremental hardware price. No request goes to a billing service. Manual mode uses average watts divided by end-to-end output tokens/s. In the app, expand **Prices in one currency**, edit the fields and click **Calculate**.

Without `--watts` and `--tps`, the latest eligible serial performance row supplies a continuous power measurement. Incomplete coverage leaves local cost blank. Check the source. Chip readings cover only part of wall power. The estimate assumes the observed joules per output token hold at your input mix. Tokens per joule equal tokens/s per watt.

Local cost per million total tokens equals joules per output token × output share × electricity price ÷ 3.6. API cost weights its two rates by token share. A year uses 365 days and a month uses 1/12 of a year. Break-even days divide purchase price by positive daily savings. Over 24 processing hours per day suppresses savings and payback. Costs exclude idle time, cooling, taxes, discounts and any differences in model quality.

### Add an offline reviewed bundle

No scores or trusted bundle hashes ship by default. Reviewers should inspect the model identity, environment, raw numeric evidence, repeated samples and workload. Publish the evidence digest and review date on a public `FLAMINGOFF/LocalBench` issue. Keep prompts, replies and local identifiers out of the evidence. A reviewer can prepare a bundle from a v3 entry using the following example. Replace the issue number and date with the actual review details.

```sh
python3 - <<'PY'
import hashlib, json, pathlib
entry = json.loads(pathlib.Path("entry.json").read_text())
evidence = pathlib.Path("reviewed-evidence.json").read_bytes()
record = dict(entry=entry, issue=123, reviewed_on="2026-12-13",
              evidence_sha256=hashlib.sha256(evidence).hexdigest())
pathlib.Path("reviewed-v1.json").write_text(json.dumps(dict(v=1, records=[record])))
PY
shasum -a 256 reviewed-v1.json
```

Distribute the SHA-256 through an independently trusted channel. Check it against the received file. Place the file in `LOCALBENCH_HOME` (default `~/.localbench`) and supply the trusted lowercase digest when running the command.

```sh
LOCALBENCH_REVIEWED_SHA256='REPLACE_WITH_TRUSTED_DIGEST' localbench insights --language en --json
```

The reader checks the entire file before accepting any record. It requires unique eligible v3 entries, identified hardware, a valid date, a positive issue number and a 64-character lowercase hexadecimal evidence digest. The limit is 4 MiB and 4,096 records. Invalid or unpinned files produce a warning and no verified entries. The digest authenticates the bytes against the trusted reference. The offline reader cannot establish who reviewed them, download the cited evidence or reproduce the benchmark. Do not use a checksum supplied only by the untrusted file sender.

## 简体中文

```sh
localbench insights --language zh --json
```

此命令离线读取本机当前内存、实验室历史、已有的[社区缓存](community.md)和可选复核包。它不会发现服务、加载模型或同步 GitHub。默认列出 M1 至 M5，设备或记录出现后续 Apple M 系列芯片时会自动加入。筛选结果为空表示缺少对应实测。

### 找到可以比较的记录

每条记录对应一行已完成的性能测试。可按芯片、内存、后端、模型与量化查看。**本机实测**来自实验室的真实运行。**社区自报**包括从文件导入的记录。**已复核**表示成绩来自已明确核对可信摘要的复核包。三类证据分开计算。同一社区记录进入可信复核包后，硬件库优先展示复核版本。

- 本机成绩要求整次运行和性能行均完成，每轮都有核心指标。仅通过 API 测试时，服务端硬件未知，此类结果不参与芯片对比或硬件建议。
- 趋势至少需要两次同芯片、同内存、同工作量、同测速口径和相同已知配置的本机测试。模型摘要、引擎、模板、分词器、KV 配置或草稿模型变化时另起一组。变化百分比按最后一次与第一次的平均生成速度计算。
- 芯片对比至少需要两款不同芯片的同来源同组成绩。按芯片与内存分别列出各次均值的中位数和记录条数。内存配置、散热和系统负载仍可能影响差异。
- 旧版社区记录、缺失实测长度的成绩和客户端估算速度仅供查看，不参与排名。具体分组见[社区榜单](community.md)。同名标签不能证明权重一致。

无法公开识别的本机模型名称在权重指纹可信时显示为 `local-` 加短摘要，本机趋势按完整指纹区分。公开提交仍显示 `other` 且不排名。缺少权重证据、引擎身份或量化未知时不比较。

### 理解模型建议

```sh
localbench insights --need coding --context 16384 --upgrade-cost 1200 --language zh --json
```

可选用途为对话 `chat`、写作 `writing`、编程 `coding`、推理 `reasoning`、长文 `long`、视觉 `vision`、检索增强 `rag` 和多步工具调用 `agent`。上下文为 1,024 至 131,072 个 token。每类用途列出建议测试。同次本机测试中，模型、权重和配置匹配的性能行可显示专项通过数和判题数。只有速度记录时，相关能力仍待验证。视觉、向量、工具等能力请先检查模型与后端支持情况。


优先建议复测相同芯片、内存和上下文下出现过的配置，依次参考本机历史、已复核记录和社区自报。显示的速度属于对应的观测记录，不能外推到另一台机器。

即使没有实测，也能查看权重体积估算。日常对话可从 8B Q8 开始筛选，编程可试 32B Q4，复杂推理可试 70B Q4。这些是测试起点，尚未验证其回答质量。理想权重 GiB 等于参数量 × 位宽 ÷ 8 ÷ 1,073,741,824。另计示例 F16 KV 缓存，字节数按 2 × 层数 × 8 个头 × 128 维 × 2 字节 × 上下文长度计算。1.5B、3B、8B、14B、32B、70B 和 120B 分别假设 24、28、32、40、64、80 和 96 层。实际模型结构各异，估算不含量化附加数据、混合精度、工作区和转换副本。实测模型缺少缓存估算时保持未知。

当前预算取一次可用内存读数减去[默认系统预留](capacity.md)。读数缺失时，物理内存减预留仅用于排除明显超额的估算。内存压力告警或权重超预算时应暂缓。理想权重加示例 KV 小于预算的 90% 才列为预检候选，其余标注余量未知。过去运行成功仅能说明当时的情况，实际加载前须针对权重文件和计划上下文重新预检。

### 计算升级收益

按所用货币输入正数升级净成本，此项可选。仅在本机芯片和内存、对照配置都有同来源、同负载、同模型、同运行引擎和所选上下文的实测记录时，比较生成速度中位数及物理内存。仅在各次功耗采样完整且来源相同时，比较每焦耳生成 token 数的中位数。单位增速成本为输入的价格除以速度中位数的正增量，未提供成本或无正增量时留空。没有可比数据时不推断升级收益。

### 自动调优

在 Mac 客户端的实验室选好后端和模型，打开**工具箱 → 优化建议**，选择用途，点击**准备参数扫描**。这会重置其余草稿选项，包括评委和实时预览。核对工作量后手动开始。完成后回到这里点击**当前报告**。切换用途或 P95 限制后点击**刷新**重新计算。

```sh
localbench optimize --backend demo --model demo:a --need coding --dry-run
localbench optimize --backend demo --model demo:a --need coding --max-p95 5 --json
localbench advisor --runs RUN_ID --need coding --json
```

用 `localbench lab-history` 返回的实验室编号替换 `RUN_ID`。演示只验证流程。实测需要本机权重或可信回环服务。下例会加载模型，换成本机文件后先加 `--dry-run` 预览，运行时请保持前台值守。

```sh
localbench optimize --backend gguf --model "$HOME/Models/target.gguf" \
  --contexts 2048,4096,8192 --batches 1,2,4 --concurrencies 1,2,4 \
  --need coding --repeat 3 --max-p95 12 --json
```

- `optimize` 调用实验室执行性能、压力和一项对应用途的专项测试。完整支持的后端默认扫描三档上下文、批量和并发，每个模型产生 21 行结果，其中三行是专项测试。受管 MLX 与 Ollama 只做串行上下文和专项测试。视觉与智能体需要兼容后端。可重复指定 `--model` 建立队列。沿用实验室的保护、恢复和历史记录机制。
- 批量与并发分别选出满足 P95 端到端延迟上限的最高实测总吞吐量，延迟单位为秒。文本批量表示同时发出的请求数，无法据此判断 GPU 内部调度。每个批量下，上下文取符合延迟约束的最大完成档。窗口越大，测试输入也越长。未设上限时只表示已测到的最大档，不能证明容量极限或质量不变。
- 至少要有两个不同档位和有效测量值才能推荐。计时证据缺失、未核实的结果可能使列表为空。结果只适用于所测负载，不自动改动系统限制或生产配置。
- `advisor` 离线读取最近 64 次完整实测，包含已归档记录，不加载模型。用 `--runs 编号甲,编号乙` 选择最多 64 个实验室编号。合成数据需显式选择，不能和实测混合。结果包含本机模型标签和运行编号，分享前请检查。
- 用途页按 `--need` 筛选相关专项。先对同题重复作答取均值，再按独立题目等权计算。至少两组配置在相同问题和设置下完成测试时，星标表示最高实测正确率，并列时同时标注。星标不代表统计显著或模型的通用能力。

### 量化、缓存与版本回溯

加 `--quant-sweep` 按名称寻找量化版本，或对受管 GGUF 使用 `--kv-types f16,q8_0,q4_0`。**量化与 KV**以可用的最高位宽为基准，按套件对比生成速度、首段等待和正确率。节省空间按权重字节数或 KV 分配估算计算。KV 对比要求权重一致且缓存设置已核实。权重量化对照使用去除精度标记后的同家族名称，不同文件仍可能存在训练或转换差异。

**AI 时光机**在系统、推理框架、同名模型修订版或 LocalBench 版本中只有一个可观察维度变化时，比较相邻的匹配记录。多项同时变化时不做单因素归因。仅纳入身份明确的受管实测，核对模型和框架指纹、芯片与内存、上下文、采样、缓存策略、题目摘要和配置。计时还需逐轮请求位置、实际 token 数、缓存命中证据和测速来源匹配。系统负载、散热和后台进程也可能造成差异。

双侧配对符号检验对计时使用每个不同提示词组的均值，对正确率使用每道题的均值。表中列出上升、下降、持平数量，以及原始 `p` 和本次请求全部检验的 Holm 校正 `p`。持平项不参加检验，非零差值不足两个时留空。回退提示要求校正后 `p` ≤ 0.05，变化方向一致，且速度降低或延迟增加至少 10%，或正确率降低至少 5 个百分点。变化较大但证据不足时建议复测。小样本及同源题目可能限制推断，解读前请核对数量。

### 本地电费与 API 成本

```sh
localbench advisor --tokens-per-day 100000 --input-share 0.75 \
  --electricity 0.30 --api-input 2 --api-output 8 --purchase 1200 \
  --watts 60 --tps 30 --json
```

示例价格使用同一货币。请按实际情况填写每日输入与输出 token 总量、输入占比 [0, 1)、每 kWh 电价、每百万输入和输出 token 的 API 单价以及购机增量成本。无需访问计费接口。手动模式用平均瓦数除以端到端每秒输出 token 数。客户端展开**费用参数**，编辑后点**计算**。

未提供 `--watts` 和 `--tps` 时，使用最近一条合格串行实测的连续功耗数据。覆盖不完整时本地成本留空。请核对功耗来源，芯片读数仅覆盖部分整机用电。估算假定当前输入比例下每输出 token 能耗保持不变。每焦耳 token 数等于每瓦的每秒生成 token 数。

每百万总 token 的本地电费为每输出 token 焦耳数 × 输出占比 × 电价 ÷ 3.6。API 成本按输入输出占比加权。每年按 365 天，月均为全年除以 12。仅每日节省为正时，用购机价除以每日节省得出回本天数。每日需要超过 24 小时则不计算节省与回本。估算不含空闲功耗、制冷、税费、折扣与模型质量差异。

### 加入离线复核包

默认不附带实测成绩或受信任的复核包摘要。复核者应检查模型身份、环境、原始数值证据、重复样本和工作量，在 `FLAMINGOFF/LocalBench` 的公开 Issue 中注明证据摘要与复核日期，避免公开提示词、回答和本机标识。可用上方英文示例中的脚本将 v3 成绩及证据摘要打包。请替换为真实的 Issue 编号与复核日期。

通过独立可信渠道获得整包 SHA-256，核对收到的文件后，将 `reviewed-v1.json` 放在 `LOCALBENCH_HOME` 下，默认目录为 `~/.localbench`。用可信的小写摘要替换下方占位符。

```sh
LOCALBENCH_REVIEWED_SHA256='REPLACE_WITH_TRUSTED_DIGEST' localbench insights --language zh --json
```

程序校验整个文件。记录须互不重复、符合 v3 排名条件、硬件已知，还需要有效日期、正整数 Issue 编号和 64 位小写十六进制证据摘要。上限为 4 MiB 和 4,096 条记录。未固定可信摘要或校验失败时，只显示警告，整包不进入已复核区。摘要能证明文件与可信参考一致。离线程序无法确认复核者身份，也不会下载证据或复现实验。请勿直接信任未知发件人随文件提供的摘要。
