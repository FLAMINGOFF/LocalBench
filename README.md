<img src="macOS/Resources/LocalBench.png" alt="" width="88" height="88" align="right">

# LocalBench

[English](#english) · [简体中文](#简体中文) · [macOS app guide / 客户端指南](macOS/README.md)

**[Download for Apple Silicon / 下载 macOS 安装包](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg)** · [SHA-256](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg.sha256) · [Releases / 历史版本](https://github.com/FLAMINGOFF/LocalBench/releases)

## English

LocalBench benchmarks local language and vision models on Apple Silicon. Compare runtimes, model sizes and quantizations using repeatable workloads. The report separates response time, accuracy, retrieval, stability and work completed in a fixed window.

### Install v0.3.0

**Apple Silicon · macOS 15 or later.** Download the DMG and its SHA-256 file above. The app includes the SwiftUI interface, command-line tool, CPython, psutil, llama.cpp b13171, MLX-LM 0.32.2 and its MLX dependencies. No Python setup is required.

1. Check the download in Terminal with `shasum -a 256 ~/Downloads/LocalBench-arm64.dmg`. Compare all 64 characters with the checksum in the `.sha256` file from the same release. Stop if they differ.
2. Open the DMG and drag **LocalBench.app** into **Applications**. Eject the disk image, then open LocalBench from Applications.
3. This build is ad hoc signed and has not been notarized by Apple. If Gatekeeper blocks it because the developer cannot be verified, use **System Settings → Privacy & Security → Open Anyway** only after verifying the checksum and trusting the source. The checksum confirms file integrity. Verify the release source separately.

Model weights, Ollama and Docker are separate. You can run the demo without any of them. LocalBench does not fetch missing weights, pull container images or change system limits.

### Benchmark Lab

Open **评测实验室** in the sidebar. Pick a backend, add models in the order to test, then select one or more suites. For a no-setup preview, keep the demo models. Results, history, HTML/JSON export and the voluntary community board are available from this page. The original **测试计划** workflow remains available for supervised calibration, paired comparisons and scheduled runs.

| Goal | Lab options |
| --- | --- |
| Measure speed alone | `performance` separates time to first text, input and generation speeds where reported, and end-to-end throughput. |
| Compare models | Repeat `--model` for a serial queue. `--quant-sweep` discovers matching quantization names and compares with the first completed model. Check the identity and workload before interpreting a delta. |
| Measure variability | `--repeat` sets measured rounds. Warm-up waves are excluded. Reports give a 95% bootstrap interval when at least two rounds supply a metric. |
| Exercise model skills | `math`, `logic`, `code`, multi-target and cross-passage `long`, `vision`, `tools`, multi-step `agent` and `custom` [JSONL](examples/sample.jsonl). |
| Test concurrency | `stress` issues 1–16 simultaneous requests per wave and reports aggregate tokens/s, error rate and request P50/P95. |
| Run local inference | Managed MLX-LM, Ollama and GGUF, or loopback LM Studio, llama.cpp, oMLX, Ollama API and other OpenAI-compatible services. |

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench lab --backend demo --model demo:a --quant-sweep --suite performance --suite math --suite stress --repeat 5 --out reports
localbench lab-models --backend lmstudio
localbench lab --backend gguf --model "$HOME/Models/Example-8B-Q4_K_M.gguf" --quant-sweep --repeat 5
localbench lab-history
```

Only the first benchmark uses synthetic data. For the other commands, start LM Studio or substitute your own local GGUF path. Managed MLX and Ollama accept serial text. Use a compatible vision server for images. Tool and agent tasks use simulated functions without executing model-generated code. A loopback service can log or forward input. Check its policies before sending sensitive data.

[Lab guide](docs/lab.md#english) · [Backends](docs/endpoints.md#english) · [Task and JSONL formats](docs/tasks.md#english) · [Opt-in leaderboard](docs/community.md#english)

### Try a classic benchmark

In the app, click **载入合成示例** (Load demo), **生成预检清单** (Preflight), then **立即开始** (Start). Open a result from history to compare individual answers or export an offline report. The app and reports currently use Chinese labels.

For Terminal, this optional alias points to the bundled CLI for the current shell session. Source installs already provide `localbench` in the activated environment.

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench doctor
localbench plan --a demo:a --b demo:b --preset studio --python \
  --mode quantization --seed 42 --out plan.json
localbench run plan.json
localbench history
```

Replace `RUN_ID` with the ID shown by `history`. Open the HTML file in `reports/` to inspect the evidence behind each result.

```sh
localbench report RUN_ID --formats html,json --out reports
```

The [sample report](examples/studio.html) uses a virtual clock and simulated Python grading. Each configuration runs 73 fixed requests plus a simulated 30-minute test. A answers 44 of 45 correctly and B answers 30 of 30 correctly. Both pass the stability check. These results show how to read the report. Capacity, speed and safety thresholds on the M5 Ultra 512 GB target still need hardware validation.

### Use local models

- **MLX-LM** accepts an absolute path to an existing model folder containing its configuration, tokenizer and complete safetensors shards. Hashing large shards can take time. Add search folders with `LOCALBENCH_MLX_PATH`, separated by colons. The managed worker runs offline and rejects models requiring custom repository code.
- **Ollama** requires a local `ollama` executable and an installed model tag. LocalBench uses the default model store or `OLLAMA_MODELS`. It starts a private loopback service, checks startup logs and `/api/status` for offline operation and rejects cloud tags, proxies and external endpoints. Missing tokenization or truncation evidence leaves a retrieval tier unverified.

Replace the example tag and path with models already on your Mac. Omit `--b` to check a single model against your targets.

```sh
localbench models list
localbench plan --a local-4bit --b /absolute/path/to/mlx --preset standard \
  --max-ttft 1 --min-zh 18 --out compare.json
```

`plan` inspects metadata and may start Ollama for local queries. Inference begins only when you execute a plan. Requests run serially. Review each tier’s memory margin and missing evidence before running `localbench run compare.json`.

**Preflight cannot guarantee safety.** Default thresholds [scale with physical memory](docs/capacity.md). A 16 GiB Mac reserves 4 GiB, warns below 3 GiB available and stops below 2 GiB. Plan flags include `--reserve-gib`, `--warning-gib`, `--emergency-gib` and `--swap-growth-gib`. Never invent capacity measurements to pass a check.

Missing components, unsupported architectures and known budget overruns block loading. Incomplete evidence can pause a run. Use `localbench run compare.json --calibrate` only while supervising an eligible plan. Each tier is checked again. For unattended runs, read the [capacity and evidence guide](docs/capacity.md) before using `profile` and `--evidence`. A single peak cannot establish every memory requirement.

### Choose a test

| Preset | Default work per configuration | What it measures |
| --- | --- | --- |
| `quick` | First run, warm-up, 5 short prompts | Compatibility and latency |
| `standard` | Quick plus 20 Chinese questions | Accuracy on the same questions |
| `studio` | Standard plus 9 retrieval questions at each of 8K, 32K, 64K and 128K, then 30 minutes at 32K if that tier passes | Input integrity, retrieval and stability |

```sh
localbench plan --a /absolute/path/to/4bit --b /absolute/path/to/8bit \
  --preset studio --contexts 8192,32768 --soak-at 32768 --same-document \
  --mode quantization --seed 42 --out studio.json
```

- **Context.** K means 1,024 tokens. Retrieval fills 98–100% of the input window after reserving 256 output tokens, using each model’s tokenizer. `--same-document` adds three shared documents per tier. Timings pair only when both sides receive the complete text and the digests match.
- **Sustained runs.** `--soak-at 0` disables the test. Omitting 32K without specifying another target also disables it. `--soak-seconds` adjusts duration. A shorter run may leave too few samples to verify stability.
- **Attribution.** The default `--mode experience` compares complete configurations. `quantization` and `runtime` require matching evidence for the other variables. The report explains any downgrade. Single-model runs only check targets.
- **Repetitions.** `--review` uses ABBA order with three repetitions per short prompt in each leg. First answers determine quality scores. The separate `--sampling recommended` plan uses three fixed seeds per quality question. Its defaults are temperature 0.7, top-p 0.9 and top-k 40. Set `--temperature`, `--top-p` and `--top-k` to match a model card. Fixed sampling uses greedy decoding. Both modes request reasoning off.
- **Time budget.** The first plan shows workload, example scenarios and common timeouts. Later estimates use completed runs on the same device and configuration. Extrapolations are marked. Timeouts stay fixed within each plan.

### Optional Python grading

For `standard` or `studio`, add `--python --image 'python@sha256:…' --min-python 9` to run ten built-in questions and set a nine-pass target. Supply a trusted, locally installed Linux Python image by full digest or `sha256:…` image ID.

After models are released, LocalBench checks the local Docker context and resource controls. Each candidate runs in a separate non-root, read-only container with no network or host mounts. Limits are 1 CPU, 256 MiB of memory, no extra swap, 32 processes, 5 seconds and 64 KiB of output. Container execution still carries risk. If isolation is unavailable, grading remains incomplete. Candidate code never falls back to host Python.

### Schedule, resume or repeat

Choose either a manual run or a scheduled window. Replace the dates with a future local window and `RUN_ID` with the appropriate history entry.

```sh
localbench schedule studio.json --zone Australia/Melbourne \
  --start 2026-12-15T22:00 --end 2026-12-16T07:00
localbench history
localbench resume RUN_ID
localbench repeat RUN_ID
localbench repeat RUN_ID --seed 73
```

Keep the scheduler running and the Mac awake. Missed windows are skipped. For an ambiguous time, supply a UTC offset or the first occurrence is used. The same plan and absolute window register once. Dispatch stops at the deadline. An in-flight request gets at most 60 seconds of grace, bounded by its original timeout.

During a run, Ctrl-C pauses and SIGTERM stops. Recovery checks resource ownership and configuration identity, skips committed scores and preserves gaps for dispatched but uncommitted quality questions. Interrupted short and sustained tests restart as full rounds. Model, engine, suite or device changes require review of a linked record. `repeat` always creates a new record.

### History and privacy

SQLite history lives at `~/.localbench/history.sqlite3`. Set `LOCALBENCH_HOME` to choose another directory. Protect the database and plans because they contain local model paths and run metadata. Prompts, raw answers and candidate code are excluded by default. Explicitly opt in with `plan --retain-raw` to save answers locally, then separately use `report --include-raw` for a distinct export containing them. HTML reports have no scripts or external assets.

Append `--json` to a subcommand for machine-readable output. Classic runs emit v2 events. Lab emits one JSON event per line. Exit code 0 means the command succeeded. Code 2 includes paused, blocked and incomplete runs. A wrong answer alone does not cause a process error.

### Run from source

Use Python 3.11 or newer in a fresh shell from the repository root. Synthetic replay works on macOS and Linux. The source CLI needs the optional `python -m pip install '.[mlx]'` for real MLX-LM models on Apple Silicon.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
localbench doctor
python -m unittest discover -v
python -m scripts.replay --check
```

To run the native interface, keep the virtual environment active and use `swift run --package-path macOS LocalBench`.

- `./macOS/build-app.sh` builds the SwiftUI app for development. It uses a separately installed CLI.
- `./macOS/build-dmg.sh` builds the self-contained app and writes `dist/LocalBench-arm64.dmg` and its checksum. Building requires an Apple Silicon Mac with macOS 15 or later, Xcode command-line tools, `zstd` and network access to fetch dependencies. The installed app can run offline.

See the [macOS build guide](macOS/README.md#english), [design](LocalBench_Design_v0.2_zh-CN.md), [capacity policy](docs/capacity.md) and [protocol and validation record](docs/validation.md). The technical references are in Chinese.

[简体中文 ↓](#简体中文)

---

## 简体中文

LocalBench 用可重复的任务在 Apple Silicon 上测试本地语言和视觉模型，比较不同推理框架、模型规模和量化版本。报告分开展示响应时间、正确率、长文检索、运行稳定性和固定时间内的完成量。

### 安装 v0.3.0

**仅适用于 Apple Silicon，需 macOS 15 或更新版本。** 下载 [LocalBench-arm64.dmg](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg) 和同一版本的 [SHA-256 校验文件](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg.sha256)。安装包内含 SwiftUI 客户端、命令行、CPython、psutil、llama.cpp b13171、MLX-LM 0.32.2 及其 MLX 依赖，无需另装或配置 Python。

1. 在终端运行 `shasum -a 256 ~/Downloads/LocalBench-arm64.dmg`。将结果中的 64 个字符与 `.sha256` 文件逐一核对。如不一致，请停止安装。
2. 打开 DMG，将 **LocalBench.app** 拖入**应用程序**文件夹。推出磁盘映像，从“应用程序”打开 LocalBench。
3. 本版本采用临时签名，未经 Apple 公证。若 macOS 因无法验证开发者而阻止打开，只有在核对校验值且信任来源后，才可前往**系统设置 → 隐私与安全性 → 仍要打开**。校验值用于确认文件完整性，发布来源需单独核实。

模型权重、Ollama 和 Docker 均需按用途另行准备。演示不依赖这三项。LocalBench 不会自动下载模型、拉取容器镜像或修改系统限制。

### 评测实验室

打开侧栏的**评测实验室**，选择后端，按顺序添加模型，再勾选一项或多项测试。保留默认合成模型即可体验。结果对比、历史、HTML/JSON 导出和自愿参与的社区榜单都在此页。原有**测试计划**保留前台校准、双模型对照与定时执行。

| 目标 | 操作与指标 |
| --- | --- |
| 独立测速 | `performance` 分开显示首段正文等待、可获得的输入与生成速度、端到端吞吐量。 |
| 批量对比 | 多次指定 `--model` 建立串行队列。`--quant-sweep` 按名称寻找相同规模的量化版本，以首个完成的模型为基准。解读差异前请核对模型身份与实际负载。 |
| 评估波动 | `--repeat` 指定正式轮数，不计预热。至少两轮有数据时给出均值的 95% 自助法置信区间。 |
| 专项能力 | 数学 `math`、逻辑 `logic`、代码 `code`、多目标检索与跨段推理 `long`、视觉 `vision`、工具调用 `tools`、多步任务 `agent`、[自定义 JSONL](examples/sample.jsonl) `custom`。 |
| 并发压力 | `stress` 每轮并发 1 至 16 个请求，统计总吞吐量、错误率与请求延迟 P50/P95。 |
| 运行后端 | 受管 MLX-LM、Ollama、GGUF，或连接本机 LM Studio、llama.cpp、oMLX、Ollama API 和其他 OpenAI 兼容服务。 |

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench lab --backend demo --model demo:a --quant-sweep --suite performance --suite math --suite stress --repeat 5 --out reports
localbench lab-models --backend lmstudio
localbench lab --backend gguf --model "$HOME/Models/Example-8B-Q4_K_M.gguf" --quant-sweep --repeat 5
localbench lab-history
```

第一条评测用合成数据。其他示例需先启动 LM Studio 或换成本机 GGUF 路径。受管 MLX 与 Ollama 支持串行文本，图片题请连接支持视觉的本机服务。工具和多步任务采用模拟函数，不执行模型生成的代码。本机服务可能记录或转发输入，发送敏感内容前请先确认服务设置。

[实验室指南](docs/lab.md#简体中文) · [后端配置](docs/endpoints.md#简体中文) · [专项题与 JSONL 格式](docs/tasks.md#简体中文) · [自愿参与的社区榜单](docs/community.md#简体中文)

### 经典测试演示

打开应用，依次点击**载入合成示例**、**生成预检清单**、**立即开始**。在历史记录中选择结果，可查看同题判定依据或导出离线报告。客户端和报告目前使用中文。

如需使用终端，可为当前会话设置以下别名。若从源码安装并已激活虚拟环境，请跳过别名设置。

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench doctor
localbench plan --a demo:a --b demo:b --preset studio --python \
  --mode quantization --seed 42 --out plan.json
localbench run plan.json
localbench history
```

把 `RUN_ID` 换成 `history` 显示的运行编号。打开 `reports/` 中的 HTML 文件即可逐题查看证据。

```sh
localbench report RUN_ID --formats html,json --out reports
```

[示例报告](examples/studio.html)采用虚拟时钟，Python 题回放预设判定结果。每套配置各做 73 次固定请求，再各跑 30 分钟虚拟持续测试。A 答对 44/45，B 答对 30/30，两者稳定性均通过。以上数据仅用于说明报告读法。M5 Ultra 512 GB 目标机的承载能力、速度和安全阈值仍需实机验收。

### 使用本地模型

- **MLX-LM** 接受已有模型目录的绝对路径，目录内需有配置、分词器和完整的 safetensors 分片。计算大分片的摘要可能较慢。可用 `LOCALBENCH_MLX_PATH` 添加搜索目录，多个目录以冒号分隔。受管子进程离线运行，拒绝依赖仓库自定义代码的模型。
- **Ollama** 需要本机已有 `ollama` 程序和本地模型标签。LocalBench 使用默认模型目录或 `OLLAMA_MODELS`，启动独立的回环服务，通过启动日志和 `/api/status` 核实离线状态，拒绝云标签、代理和外部地址。分词或截断证据不全时，检索档标为未验证。

将示例标签和路径换成本机已有模型。省略 `--b` 即可仅检查单个模型是否满足目标。

```sh
localbench models list
localbench plan --a local-4bit --b /absolute/path/to/mlx --preset standard \
  --max-ttft 1 --min-zh 18 --out compare.json
```

`plan` 检查元数据，可能启动 Ollama 进行本地查询。只有执行计划时才发起推理。请求串行执行。请先复核各档内存余量和缺失证据，再运行 `localbench run compare.json`。

**容量预检不能保证安全。** 默认阈值[根据物理内存分档](docs/capacity.md)。例如 16 GiB 的 Mac 默认预留 4 GiB，可用内存低于 3 GiB 时预警，低于 2 GiB 时紧急停止。可在计划中指定 `--reserve-gib`、`--warning-gib`、`--emergency-gib` 和 `--swap-growth-gib`。不要为了通过预检而虚填实测数据。

缺少组件、架构不兼容或已知超预算时会阻止加载。证据不足时可能暂停。只有符合校准条件且有人值守时，才使用 `localbench run compare.json --calibrate`，程序会逐档复核。无人值守前请先阅读[容量和测量依据](docs/capacity.md)，了解 `profile` 和 `--evidence`。单次峰值无法证明所有内存需求。

### 选择测试内容

| 预设 | 每套配置的默认任务 | 适合判断 |
| --- | --- | --- |
| `quick` | 首跑、预热、5 道短题 | 兼容性和交互速度 |
| `standard` | quick 加 20 道中文题 | 同题正确率 |
| `studio` | standard 加 8K、32K、64K、128K 各 9 道检索题，32K 通过后持续测试 30 分钟 | 输入完整性、检索和稳定性 |

```sh
localbench plan --a /absolute/path/to/4bit --b /absolute/path/to/8bit \
  --preset studio --contexts 8192,32768 --soak-at 32768 --same-document \
  --mode quantization --seed 42 --out studio.json
```

- **上下文**　K 按 1,024 个 token 计算。检索题用各自的分词器将扣除 256 个输出 token 后的窗口填到 98% 至 100%。`--same-document` 每档另加三份相同文档，只有双方均完整接收且摘要一致才配对计时。
- **持续测试**　`--soak-at 0` 可关闭持续测试。省略 32K 且未指定其他目标档时也会关闭。`--soak-seconds` 可调整时长。时长过短可能导致稳定性证据不足。
- **对照模式**　默认 `--mode experience` 比较完整配置。`quantization` 和 `runtime` 会核验其他变量的对照条件，证据不足时报告会说明降级原因。单模型仅检查目标。
- **复核与采样**　`--review` 使用 ABBA 顺序，每轮短题重复三次。质量题只取首答计分。`--sampling recommended` 为独立采样计划，每道质量题使用三个固定种子。默认温度 0.7、top-p 0.9、top-k 40，可按模型卡用 `--temperature`、`--top-p`、`--top-k` 覆盖。固定档采用贪心解码。两档均尝试关闭思考。
- **时间预算**　初次计划提供工作量、条件算例和共同限时。后续从同设备、相同配置的已完成记录估时，外推值会标明。每档限时生成后即锁定。

### 可选 Python 判题

在 `standard` 或 `studio` 计划中加 `--python --image 'python@sha256:…' --min-python 9`，启用内置 10 题并设置通过 9 题的目标。请用已安装且可信的 Linux Python 镜像完整摘要或 `sha256:…` 镜像 ID。

全部模型释放后，LocalBench 才检查本机 Docker 上下文和资源限制。每道题使用独立容器，非 root、断网、只读且无宿主挂载。每题限 1 核、256 MiB 内存、无额外交换、32 个进程、5 秒和 64 KiB 输出。容器执行仍有风险。隔离条件不满足时判题记为未完成，候选代码不会在宿主 Python 中运行。

### 排程、恢复与复测

手动执行和排程二选一。请换成未来的本地时间窗口，并用历史记录中对应的运行编号替换 `RUN_ID`。

```sh
localbench schedule studio.json --zone Australia/Melbourne \
  --start 2026-12-15T22:00 --end 2026-12-16T07:00
localbench history
localbench resume RUN_ID
localbench repeat RUN_ID
localbench repeat RUN_ID --seed 73
```

排程进程需保持运行，电脑需保持清醒。错过窗口不补跑。遇到重复时刻可指定 UTC 偏移，未指定时取第一次。相同计划和绝对起止时间只登记一次。到点停止派题，在途请求最多宽限 60 秒且不超过原截止时间。

运行中按 Ctrl-C 暂停，SIGTERM 停止。恢复前检查资源归属和配置变化。已提交题不重复计分，已派发但未提交的质量题保留缺口。中断的短测和持续测试另开整轮。模型、引擎、题库或设备有变化时，需先复核关联记录。`repeat` 始终新建记录。

### 历史与隐私

SQLite 历史存放在 `~/.localbench/history.sqlite3`，可用 `LOCALBENCH_HOME` 更换目录。数据库和计划包含本地模型路径及运行信息，请妥善保管。默认不存提示词、回答原文或候选源码。需回看时用 `plan --retain-raw` 主动保留回答，再用 `report --include-raw` 单独导出。含原文的报告使用不同文件名。HTML 无脚本、无外部资源。

各子命令可在末尾加 `--json`。经典运行逐行刷新 v2 事件，实验室逐行输出 JSON 事件。退出码 0 表示命令成功，2 包括暂停、被阻止或未完成。单题答错不会导致进程报错。

### 从源码运行

在新终端中进入仓库根目录，使用 Python 3.11 或更新版本。macOS 和 Linux 均可运行合成回放。若要在 Apple Silicon 上实测 MLX-LM 模型，还需在虚拟环境中执行 `python -m pip install '.[mlx]'`。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
localbench doctor
python -m unittest discover -v
python -m scripts.replay --check
```

激活虚拟环境后，可执行 `swift run --package-path macOS LocalBench` 启动原生客户端。

- `./macOS/build-app.sh` 仅构建开发用 SwiftUI 客户端，需配合已另行安装的命令行使用。
- `./macOS/build-dmg.sh` 构建内置运行环境的完整应用，生成 `dist/LocalBench-arm64.dmg` 及其校验文件。构建需使用运行 macOS 15 或更新版本的 Apple Silicon Mac，并安装 Xcode 命令行工具和 `zstd`。构建时需联网获取依赖，安装后的应用可离线运行。

另见[客户端构建指南](macOS/README.md#简体中文)、[设计文档](LocalBench_Design_v0.2_zh-CN.md)、[容量策略](docs/capacity.md)和[协议与验收记录](docs/validation.md)。

[English ↑](#english)

## Contributors

[FLAMINGOFF](https://github.com/FLAMINGOFF)
