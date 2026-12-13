# Mac AI 体检 · Mac AI checkup

## 中文

在「AI 体检与芯片」按「一键 AI 体检」。默认使用可识别的最小本地模型，按权重字节数排序。也可指定 GGUF 文件、MLX 目录或本地 Ollama 标签。需要相应的本地运行时。GGUF 自动发现读取环境变量 `LOCALBENCH_GGUF_PATH`，多个目录以冒号分隔。全程本地串行运行，体检不下载模型，不接入公共服务或模拟数据。额外探测可能历时数分钟到数小时，前台可随时停止。命令行需显式开启额外探测。

~~~sh
localbench checkup-protocol --json
localbench checkup --probe-context --context 32768 --probe-models --out report.json
localbench checkup-history --json
localbench checkup-show RUN_ID --json
~~~

- 基准固定在 8192 token，种子 42，并发 1，温度 0，关闭思考模式的请求参数，以后端实际支持为准。运行前核对模型 SHA-256，并在每次启动前复查。复现时使用下方的 `--reference` 固定同一份模型。MLX 使用文件集合摘要，Ollama 使用清单摘要并额外记录子清单，GGUF 按分片顺序计算完整摘要。没有指定统一的下载模型。模型、后端、运行时或提示词指纹不同的测量不可直接对比。
- 先预热 1 次，再用 10 条不同提示词测量 512 输入、128 输出。评分要求每次模板计数与后端计数一致、无截断、窗口符合、输出足额，无已知缓存命中。未知缓存状态仍保留，不能解释为冷启动。额外试载不参与评分。
- 长文的 3 道独立题覆盖约 10%、50%、90% 的位置。输入占扣除 256 token 后窗口的 98% 至 100%。必须核对模板计数、实收 token、实际窗口和截断标记，且 3 题都答对才继续升档。上限可设 8K、16K、32K、64K、128K。实测最高档只是本轮下界，达到上限或部分未验证时无法判断真正极限。
- 额外模型按已安装权重大小试载。每次重新预检、独立加载、生成简短回答并检查释放。内存采样缺失、交换增长、压力保护、失败或释放未确认都会阻止继续升档。体积最大的已通过文件只证明短请求能运行，不能证明质量、长文能力或长期稳定。未知工作区仍须受监管前台校准，体检不授予无人值守许可。
- 「推荐与升级」按用途和上下文筛选，分别标注本机记录、复核记录、自报与估算。估算按示例 F16 KV 和理想权重计算，不含工作区。升级测算要求同来源、同配置和相同工作负载的另一台 Mac 实测。每新增 token/s 成本为输入净成本除以实测速度增量，增量非正或缺数据时留空。

### 评分与回退

各项 0 至 100 分，线性目标固定在协议中。对未支持的项目、缺失计数、估算速度或功耗覆盖不完整保留空值。总分是六项齐备时的加权和。等级 S、A、B、C、D 的下限依次为 90、80、65、50、0。这是模型与硬件的联合成绩。分项定义见下方中英表格。

自动对照本机上一份同芯片、内存、模型、运行时、配置和提示词指纹的完整记录。生成速度降低至少 10%、首段延迟升高至少 10% 或分项下降至少 5 分会提示复测。能效只对比同来源功耗。系统版本单独记录，提醒不能判定原因。默认保留指标、用例摘要和本机模型标签，不保留提示词或回答。历史存在 `$LOCALBENCH_HOME/checkups.sqlite3`，默认目录为 `~/.localbench`。导出前请检查模型名和机器信息。

| 分项 / Dimension | 权重 / Weight | 规则 / Rule |
| --- | --- | --- |
| 推理 / Inference | 25% | 70 × min(1, median native decode token/s ÷ 100) + 30 × min(1, 0.5 s ÷ median TTFT) |
| 质量 / Quality | 25% | 数学、逻辑、代码输出各 2 题的通过率 × 100 / Pass percentage across two each of math, logic and code-output questions |
| 长上下文 / Long context | 15% | 8K 三个位置全部核实长度后按正确率计 / Accuracy over three length-verified 8K retrieval cases |
| 能效 / Efficiency | 15% | 100 × min(1, 0.25 ÷ J/token), 10 次完整请求连续测量 / Continuous power coverage across all ten calls |
| 短时稳定 / Stability | 10% | 100 × max(0, 1 − CV ÷ 0.30), CV 为速度总体标准差除以平均值 / population SD of throughput divided by mean. 交换增长记零 / Swap growth scores zero |
| 智能体与工具 / Agent & tools | 10% | 两道函数调用和两道多步任务通过率 × 100 / Pass percentage across two tool and two multi-step agent cases |

## English

Open **Checkup & chips → Run AI checkup**. Automatic selection uses the smallest recognized local model by weight size. Alternatively choose an existing GGUF file, MLX directory or local Ollama tag. Install its runtime first. Set `LOCALBENCH_GGUF_PATH` to a colon-separated list of directories for automatic GGUF discovery. The checkup runs one managed local session at a time. No model downloads, hosted endpoints or synthetic substitutions occur. Extra probes can take minutes to hours. Stop in the app or use Ctrl-C. The CLI opts into the two optional probes separately.

The standard protocol uses an 8192-token window, seed 42, one slot, temperature zero and requests thinking off where supported. Each launch checks the expected model digest. Pin the same local artifact on other Macs using `--reference`. MLX uses a file-set digest, Ollama uses the parent manifest with its child recorded separately, and GGUF hashes all shards in order. There is no mandatory model download. Compare only matching artifact, backend, runtime and workload fingerprints.

After one warmup the ten measured prompts target exactly 512 input and 128 generated tokens. Performance, short-run stability and energy require matching template and server counts, full output, verified window and no truncation or known cache hits. Unknown cache counters stay unknown. Quality, long context and agent tasks are graded separately. Simulated tool environments check actual model calls without giving the model access to OS tools. Six measured scores are required for a weighted total. S, A, B, C and D start at 90, 80, 65, 50 and 0. Scores reflect this model on this machine. The targets are fixed protocol conventions. See [telemetry](telemetry.md) for optional power sources and measurement boundaries.

The three retrieval prompts place a target near 10%, 50% and 90% of the document. They fill 98–100% of the window after reserving 256 tokens. The next tier requires three correct answers, matching independent counts, the actual context and explicit truncation evidence. The ladder is 8K → 16K → 32K → 64K → 128K. Extra models are tried in weight order with a short generation. Each session rechecks memory and releases its own runner. Missing memory evidence, swap growth, pressure, runtime errors or unconfirmed cleanup stop further escalation. The largest successful weight file and window are lower bounds among tested candidates. They cannot establish sustained stability or authorize an unattended run.

**Advice & upgrades** filters by purpose and context. Estimates use illustrative F16 KV and ideal weights, excluding workspaces. Record sources remain separate. The calculator needs matching provenance and workloads measured on both machines. Cost per extra token/s divides net upgrade cost by the measured throughput gain and stays blank for missing or nonpositive gains.

Each completed checkup is compared with the previous completed local record for the same chip, memory, runtime, artifact, configuration and prompts. A ≥10% throughput drop, ≥10% TTFT increase or ≥5 point dimension drop prompts a retest. Energy comparisons require matching power sources. OS versions are recorded separately. An alert cannot establish cause. History under `$LOCALBENCH_HOME/checkups.sqlite3` (default `~/.localbench`) retains metrics, case digests and model labels. Prompts and replies are excluded. Inspect model names and device info before sharing.

## 目标 Mac 验收 · Verification on a target Mac

在每台目标机上显式指定芯片、内存与固定模型摘要。命令从项目根目录运行。例中芯片和内存请替换为目标机的实际值。脚本拒绝非原生 Apple Silicon 和硬件不匹配，退出码 0 仅表示所选自动化项目通过。真实压力、联网、夜间调度和隐私仍须单独留证。加 `--require-score` 可强制要求完整总分。

Run from the repository root on each target machine. Replace chip and memory with its actual values. The script rejects non-native hosts and chip or RAM mismatches before starting. Exit 0 covers only the selected automatic checks. Add `--require-score` to require all six dimensions. Preserve each device's evidence file separately.

~~~sh
localbench doctor --json
MODEL=/absolute/path/to/reference.gguf
SHA=$(shasum -a 256 "$MODEL" | cut -d' ' -f1)
localbench checkup --backend gguf --model "$MODEL" --reference "$SHA" --json
python3 -m scripts.verify_mac --chip "Apple M4 Pro" --memory-gib 24 \
  --backend gguf --model "$MODEL" --reference "$SHA" \
  --probe-context --context 32768 --out private-m4pro-24.json
~~~

示例摘要命令只适用于单文件 GGUF。跨机器复测应将首次确认的摘要固定下来。The hash command assumes a single-file GGUF. Carry the original verified digest to each additional Mac.

- **T03** 断网分别验证 MLX 与 Ollama，核对清单和进程树外连。With networking disabled, check each managed backend, artifact identities and process-tree egress separately.
- **T07** 核对 32K、内存采样和释放。真实压力事件另记触发和停止时间及进程归属，无须主动耗尽内存。Record actual pressure events, stop latency and process ownership separately from the 32K run. Avoid inducing memory exhaustion.
- **T08** 脚本另跑 30 对固定管道样例，目标中位偏差绝对值小于 1%。The separate controlled pipe fixture runs 30 alternating pairs, targeting absolute median paired overhead below 1%. Model safeguards stay enabled.
- **T09** 用独立计划运行两次夜间窗口，核对计分、截止时间和残留进程。Complete two distinct scheduled windows and verify scoring, deadlines and cleanup from their histories.
- **T12** 以唯一标记核对数据库、日志及导出，再做浏览器断网检查。Inspect the database, logs and exports for a unique marker, then run `python3 scripts/check_report.py examples/studio.html` with Playwright and Chromium installed.
