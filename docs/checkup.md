# Mac AI 体检 · Mac AI checkup

## v0.6 体检范围 · Checkup scope

在 Mac 界面选择模式和范围。默认按标准模式顺序测硬件、主模型和可选探测。不安装模型也能单独测硬件。命令行默认只测模型，可显式添加硬件。选择「对照报告」后运行会比较同协议实测。「导出体检」保存 JSON，包含本机芯片、系统、模型标签和测量数据。导入文件按未经独立核实的外部证据展示，不参与本机趋势或榜单。

Choose the mode and scope in the Mac app. The default runs hardware before the selected model. Hardware-only works without installed models. The CLI defaults to model-only. Select a prior report before starting to compare a matching device workload. Exported JSON includes chip, OS, model labels and measurements. External files remain unverified, separate from local trends and leaderboards.

| 模式 / Mode | 定时请求 / Calls | 质量题 / Quality | 检索 / Retrieval | 工具 / Tools | 硬件每段 / Per hardware phase | 持续 GPU / Sustained GPU |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 快速 / quick | 3 | 3 | — | — | 1 s | — |
| 标准 / standard | 10 | 6 | 3 | 4 | 3 s | 60 s |
| 专业 / pro | 20 | 12 | 9 | 4 | 5 s | 300 s |

~~~sh
localbench checkup --hardware-only --mode quick
localbench checkup --hardware-only --mode standard --out first-mac.json
localbench checkup --hardware-only --mode standard --compare first-mac.json --out second-mac.json
localbench checkup --mode pro --hardware --probe-context --context 32768
localbench checkup --backend gguf --model /absolute/reference.gguf --devices --agent-mode portable
localbench checkup-protocol --hardware --mode standard --json
~~~

### 分开理解三组分数 · Three different scores

**模型能力 / Model capability** — LocalBench-Checkup-2 的 model_score 为回答质量 50%、长度核实后的长文正确率 30%、工具与智能体 20%。三项须齐备。工具在本地模拟环境中核对函数、参数、顺序和最终答案。GGUF 默认请求原生工具调用。MLX 与 Ollama 默认使用文本协议，每轮提交工具定义和对话，要求生成一个严格 JSON 调用，逐步反馈已验证的模拟结果。文本调用只衡量调用决策，不能证明原生 API 集成。协议签名区分两者。Ollama 尚无独立模板计数，保留质量、工具、速度原始数据，但不计长文、固定长度测速分或模型总分。缺项原因见 missing_reasons。

LocalBench-Checkup-2 requires 50% quality, 30% verified long-context accuracy and 20% agent/tool accuracy for model_score. GGUF defaults to native tool requests. MLX and Ollama use a portable transcript with schemas and strict JSON decisions. Matching calls receive simulated tool outputs. No generated request can execute system tools. Portable results assess decisions only. Native and portable protocols have different fingerprints. Ollama lacks independent template counts, so its measured speed, quality and tool results remain visible while length-dependent scores and the model total stay unavailable. See missing_reasons for each exclusion.

**联合成绩 / Joint grade** — overall 和 grade 继续按下表计算六项联合成绩。快速模式不计算总分。主模型先探测上下文，之后才试载其他模型。GGUF 发现仅读取头和分片大小，加载前核实完整摘要。只有按摘要反查模型时可能提前读取全部权重。选择 --devices 会在独立会话中比较同一个 GGUF 模型的 CPU 和 GPU 配置，每次预热后测三个固定提示词。只有日志核实零 GPU 层或完整卸载、长度和计时齐全才计入倍率。GPU 卸载仍可能涉及 CPU 工作。

The existing six-axis overall and grade are joint model/runtime measurements. Quick runs have no totals. Primary context probes now precede additional model probes. Discovery reads GGUF headers and sizes, with full digest verification at launch. A search by digest alone may still read all weights. The optional --devices path compares separate CPU and GPU sessions for the same GGUF using one warmup and three fixed prompts each. Speedup requires logged zero GPU layers or complete layer offload, matching prompt digests, exact lengths and native timing. GPU offload can involve CPU operations.

**独立硬件分 / Independent hardware score** — LocalBench-Hardware-1 固定 LB-FFN-1 输入和网络权重，SHA-256 为 91824e8311a0ecef8fe2697c6574943121bebc65b9ddd2dcca481a894e3a4f47。使用固定种子的 FP32 前馈网络，64 行，512→2048→512，ReLU。CPU 用 Accelerate，GPU 用 Metal Performance Shaders 与 Metal，计时包含提交与等待，运行前逐元素对照 CPU。FFN/s 是每秒输入行数。32K 注意力为 CPU 单头、维度 256、单查询的计算吞吐，不能证明模型理解长文。复制带宽是 64 MiB 内存复制的读写总量，缓存可能影响结果。持续阶段能效含辅助进程启动和其他同时活动，按采样来源说明，跨来源不比较。完整硬件分要求全部六项及连续功耗。缺少传感器时保留空值，不会提权。

LocalBench-Hardware-1 pins both generated FP32 weights and input to the LB-FFN-1 digest above. It measures 64-row batches through 512→2048→512 with ReLU. Accelerate runs the CPU workload. Metal Performance Shaders and a Metal activation run on GPU with synchronized host timing and CPU readback checks. FFN/s counts processed rows. The 32K CPU attention benchmark uses a single 256-dimensional query and head. It cannot validate model comprehension. The transfer measurement sums read and write bytes of 64 MiB copies and may include cache effects. Energy includes helper startup and concurrent activity in the measured domain. Percent changes use the supplied file as baseline. Compare energy only across matching sources. All six hardware components and continuous power are required. Missing sensors remain unscored. No automatic privilege elevation occurs.

| 硬件分项 / Hardware | 权重 / Weight | 达到满分的协议目标 / Fixed full-scale targets |
| --- | ---: | --- |
| CPU | 20% | 100,000 FFN/s |
| GPU | 25% | 300,000 FFN/s |
| 内存 / Memory | 15% | 40% at 64 GiB + 60% at 150 GB/s copy |
| 长上下文计算 / Attention | 15% | 1,500 queries/s |
| 能效 / Energy | 15% | 0.05 mJ per sustained FFN row |
| 稳定 / Sustained | 10% | min(1, median last 10 s / median first 10 s) × max(0, 1 − CV / 0.30) |

各吞吐量取每秒样本的中位数，按目标比例封顶，能效取目标除以实测。协议目标不是芯片厂商指标。Throughput uses median one-second windows and saturates at the target. Energy scales inversely. These targets are scoring conventions.

硬件测试开始前须在系统保留量之外留出 512 MiB。8 GiB 和 16 GiB 机器共需至少 4.5 GiB 可用内存。内存压力过高时请关闭闲置应用再试。The hardware probe requires 512 MiB above the system reserve, or 4.5 GiB free on 8 and 16 GiB machines. Close unused apps and wait for normal pressure before retrying.

DMG 内置工具。从源码运行可编译同一工具。The DMG includes the helper. To build it for a source checkout on Apple Silicon, run

~~~sh
xcrun swiftc -O -framework Accelerate -framework Metal -framework MetalPerformanceShaders \
  macOS/Tools/CheckupHardware.swift -o /tmp/localbench-hardware
export LOCALBENCH_HARDWARE_TOOL=/tmp/localbench-hardware
~~~

## 中文 · 标准模型协议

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

## English · Standard model protocol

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

### M1–M5 覆盖核对 · Hardware coverage audit

在各目标机分别保存含硬件的标准或专业验收结果，再收集到本地核对。脚本会报告缺少的系列与被拒绝的文件。文件检查不能替代独立的设备认证。Run the first command separately on each device with its actual chip and memory. Audit the collected local files together. The matrix reports absent families and rejected files. It cannot attest to authenticity.

~~~sh
python3 -m scripts.verify_mac --chip "Apple M4 Pro" --memory-gib 24 --hardware-only --out m4.json
python3 -m scripts.verify_mac --matrix m1.json m2.json m3.json m4.json m5.json --out coverage.json
~~~
