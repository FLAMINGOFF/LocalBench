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

### 加入离线复核包

默认不附带实测成绩或受信任的复核包摘要。复核者应检查模型身份、环境、原始数值证据、重复样本和工作量，在 `FLAMINGOFF/LocalBench` 的公开 Issue 中注明证据摘要与复核日期，避免公开提示词、回答和本机标识。可用上方英文示例中的脚本将 v3 成绩及证据摘要打包。请替换为真实的 Issue 编号与复核日期。

通过独立可信渠道获得整包 SHA-256，核对收到的文件后，将 `reviewed-v1.json` 放在 `LOCALBENCH_HOME` 下，默认目录为 `~/.localbench`。用可信的小写摘要替换下方占位符。

```sh
LOCALBENCH_REVIEWED_SHA256='REPLACE_WITH_TRUSTED_DIGEST' localbench insights --language zh --json
```

程序校验整个文件。记录须互不重复、符合 v3 排名条件、硬件已知，还需要有效日期、正整数 Issue 编号和 64 位小写十六进制证据摘要。上限为 4 MiB 和 4,096 条记录。未固定可信摘要或校验失败时，只显示警告，整包不进入已复核区。摘要能证明文件与可信参考一致。离线程序无法确认复核者身份，也不会下载证据或复现实验。请勿直接信任未知发件人随文件提供的摘要。
