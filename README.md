<img src="macOS/Resources/LocalBench.png" alt="" width="88" height="88" align="right">

# LocalBench

[English](#english) · [简体中文](#简体中文) · [macOS app guide / 客户端指南](macOS/README.md)

**[Download for Apple Silicon / 下载 macOS 安装包](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg)** · [SHA-256](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg.sha256) · [Releases / 历史版本](https://github.com/FLAMINGOFF/LocalBench/releases)

[Website and leaderboard / 官网与榜单](https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site) · [Scores API / 成绩数据](https://raw.githubusercontent.com/FLAMINGOFF/LocalBench/board-data/api/v2/index.json) · [API guide / 接口说明](docs/web.md)

| Home / 首页 | Synthetic walkthrough / 合成回放演示 |
| --- | --- |
| ![LocalBench for macOS](docs/screenshots/home.png) | ![Native app walkthrough using synthetic data](docs/screenshots/walkthrough.gif) |

[Dark mode / 深色模式](docs/screenshots/dark.png) · [Focus view / 专注视图](docs/screenshots/focus.png) · [Benchmark Lab / 评测实验室](docs/screenshots/lab.png) · [Results / 测试结果](docs/screenshots/results.png)

## English

LocalBench tests local AI models on Apple Silicon. Check what your Mac can run, compare runtimes and quantizations, and see how speed, accuracy, retrieval and energy use change across repeatable workloads.

### Install v0.7.0

**Apple Silicon · macOS 15 or later.** Download the DMG and its SHA-256 file above. The app includes the SwiftUI interface, command-line tool, CPython, psutil, cryptography, llama.cpp b13171, MLX-LM 0.32.2 and its MLX dependencies. No Python setup is required.

1. Check the download in Terminal with `shasum -a 256 ~/Downloads/LocalBench-arm64.dmg`. Compare all 64 characters with the checksum in the `.sha256` file from the same release. Stop if they differ.
2. Open the DMG and drag **LocalBench.app** into **Applications**. Eject the disk image, then open LocalBench from Applications.
3. This build is ad hoc signed and has not been notarized by Apple. If Gatekeeper blocks it because the developer cannot be verified, use **System Settings → Privacy & Security → Open Anyway** only after verifying the checksum and trusting the source. The checksum confirms file integrity. Verify the release source separately.

Model weights, Ollama and Docker are separate. You can run the demo without any of them. A benchmark never pulls missing weights, container images or changes system limits. The optional reference installer requires an explicit download.

You can also install the app and CLI from the project’s own Homebrew tap. The same signing limitations apply.

```sh
brew tap flamingoff/localbench https://github.com/FLAMINGOFF/LocalBench.git
brew install --cask flamingoff/localbench/localbench
```

### Start with a question

| I want to… | Where to start |
| --- | --- |
| Check this Mac in seconds | Click **Quick hardware test** on Home. It runs a fixed CPU, GPU, attention and memory workload with no model download. Quick mode has no overall grade. |
| Compare two Macs | Use the [pinned Qwen reference](docs/checkup.md) on both devices. Compare only matching profiles. A full hardware score requires all six measurements, including energy. Eligible runs export a QR certificate as PDF, PNG, JSON or HTML. |
| Decide what fits | Open **Toolbox → Optimization** for the compatibility map, performance diagnosis, shopping scenarios and independent retesting. Enter your own prices. Estimated memory and observed throughput are shown separately. |
| Try my work | Use **Toolbox → Task library** to create one of ten everyday workloads, generate a concealed set or inspect and install a [data-only plug-in](docs/sdk.md). Checkpoints and recovery controls are here too. |
| Monitor a long run | Switch to the focused progress view, float the live monitor or add the LocalBench RAM snapshot from the macOS widget gallery where available. The system chooses the refresh interval. |

### First run

Open **Home → Try synthetic replay** for a demo without weights. Choose **Settings & diagnostics** for English, Simplified Chinese, Japanese or Korean. Use **Benchmark Lab** for experiments and **Test plan** for classic paired comparisons, supervised calibration and scheduled runs.

From Terminal, skip the alias if you installed from source. These examples preview a batch sweep, simulate two small runs and read offline hardware advice. The demo cannot establish your Mac’s speed. The upgrade example uses a hypothetical net cost in your currency.

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench lab-preview --backend demo --model demo:a --suite prefill --suite decode --batches 1,2,4 --language en
localbench lab --backend demo --model demo:a --suite performance --suite stress \
  --contexts 2048,4096 --concurrencies 1,2,4 --repeat 3 --language en --out reports
localbench lab --backend demo --model demo:a --suite bilingual --suite rag \
  --task-language en --difficulty medium --limit 3 --repeat 1
localbench lab-history
localbench insights --need coding --context 8192 --upgrade-cost 1200 --language en --json
```

### Check your Mac

In **Checkup & chips**, start a supervised checkup with installed GGUF, MLX or Ollama weights. The baseline uses an 8K window. Measure inference, answer quality, long-context retrieval, energy efficiency, short-term stability and agent tasks. The overall grade requires evidence for all six. Missing power counters or unsupported tool calls can leave the grade blank. Compare with previous matching checkups.

- `localbench checkup-protocol --json` shows the scoring targets and task fingerprints without loading a model.
- `localbench checkup --probe-context --context 32768` loads a local model and tries larger windows only after lower tiers pass. Keep it in the foreground. `--probe-models` allows additional installed models to be tried one at a time.
- `localbench insights` screens sizes for chat, writing, coding, reasoning, long documents, vision, RAG and agents. Estimates include illustrative F16 KV storage. Preflight the actual files. Speed and efficiency changes require matching measurements. Upgrade cost per extra token/s requires a positive speed gain and an explicit price.

### Find a configuration that fits

1. Use `localbench checkup --hardware-only --mode quick` to try the CPU and Metal tests without model weights. For a longer run choose `standard` or `pro`. Hardware and model scores are separate. Missing measurements remain blank.
2. Preview a tuning run with `localbench optimize --backend demo --model demo:a --need coding --dry-run`. For measurements select a real model and remove `--dry-run`. Set `--max-p95` in seconds to filter configurations by latency.
3. Open `localbench advisor --need coding --language en --json` to inspect prior runs. [Model selection and costs](docs/insights.md) explains how to compare versions, check regressions and estimate local electricity and API expense.

The [Mac workspace](macOS/README.md) adds dashboard controls, queue priorities, chart zoom, a task editor and keyboard navigation. Both classic and Lab HTML reports accept `--language en`, `zh`, `ja` or `ko`. Some diagnostics keep their original language.

### Repeat a standard run

```sh
localbench checkup-protocol --standard-reference --json
localbench standard-model --download
localbench checkup --standard-reference --out first-mac.json
localbench compatibility --memory 64 --context 8192 --json
localbench performance-doctor --language en --json
```

Only the explicit download fetches the pinned 491,400,032-byte Qwen2.5-0.5B-Instruct Q4_K_M model from Hugging Face. You can instead provide the matching local file. The hardware score uses a separate fixed network. A local percentile compares matching past runs on this installation. A digest verifies the certificate contents, without establishing hardware identity.

### Benchmark Lab

Version 0.7 has **40 suites**. The [task guide](docs/tasks.md) describes 96 additional daily tasks, semantic duplicate checks, independent answer keys and 19 external evaluation profiles. Use `localbench standards` to inspect the supported workflows. Official evaluation requires the corresponding datasets and upstream tools.

```sh
localbench task-pack daily --out daily
localbench lab --backend demo --model demo:a --suite custom --dataset daily/dataset.jsonl --repeat 1 --limit 0
localbench optimize --backend demo --model demo:a --goal balanced --dry-run
```

`conversation` separates initial and follow-up latency. `--auto-concurrency` scans the selected load levels. Tail percentiles need enough samples, and text chunk jitter depends on buffering. See [Lab](docs/lab.md), [power, MoE and endurance evidence](docs/telemetry.md) and [configuration export](docs/insights.md).

Choose a backend, add models in order, select suites and click **Preview workload**. Review rows, rounds, cases and the minimum request count. Multi-step and sustained tasks may issue additional requests. Historical duration estimates depend on previous matching measurements.

| Goal | Lab options |
| --- | --- |
| Measure speed | `performance` separates first-text latency, available input and generation rates and end-to-end throughput. `prefill` requests one output token. `decode` uses a short prompt. `--repeat` excludes warm-ups. Metrics with at least two rounds get a 95% bootstrap interval. |
| Check startup and endurance | `startup` tests a freshly started managed backend. Use `--suite soak --duration 28800 --repeat 1` for eight hours. Long tests retain bounded samples and request totals. |
| Study parallel work | `stress` and `mixed` accept `--concurrencies 1,2,4` up to 16. `mixed` staggers multiple workloads. `resident` probes 2–8 explicitly selected models on existing services. `--batches` varies concurrent requests or embedding array size. The server controls GPU scheduling. |
| Compare configurations | Repeat `--model` for a queue. Use `--quant-sweep`, `--peer BACKEND=MODEL` or `--auto-runtime`. Check weights and workloads before attributing a difference. `--contexts` varies target input length. Managed GGUF supports `--kv-types` and `--draft` with a no-draft baseline. |
| Investigate bottlenecks | Combine `--input-sizes` and `--output-sizes` in `performance`. Test repeated prefixes with `--suite prefix`. Inspect per-round cache evidence and distinguish measured rates from hardware estimates. |
| Tune generation | Set `--temperature`, `--top-p`, `--top-k` and `--think`. Services may ignore unsupported settings. Reasoning token counts and MoE configuration are displayed where available. |
| Test skills | The 27 built-in banks contain 14,868 cases, including 6,894 Chinese–English pairs and 1,080 English tasks. Try reading, reasoning, code generation, OCR, tool selection and multi-step tasks. 54 pairs are individually written. Template variants account for the rest. Filter tagged tasks with `--task-language` and `--difficulty`. Start with the default subset or request complete selected banks with `--limit 0`. |
| Test multimodal and retrieval models | Try `vision`, `document`, `table`, `chart`, WAV tones in `audio` and four ordered images in `video`. `rag` compares BM25, character trigrams and rank fusion on local text and checks citations. `embedding` and `reranker` measure Recall@1, mean reciprocal rank and speed. |
| Bring a dataset | Use `--suite custom --dataset examples/sample.jsonl` with the [sample](examples/sample.jsonl). `--format` supports 34 additional local formats including MMLU-Pro, C-Eval, GPQA, LiveCodeBench, BFCL, MTEB and DocVQA. Local rubrics differ from official evaluations. SWE-bench Verified supports local diff comparison, [prediction export and external report checks](docs/swe.md#english). Executable Python checks require an isolated Docker judge and `--judge-image`. |

Use managed MLX-LM, Ollama or GGUF, or connect to loopback LM Studio, llama.cpp, oMLX, Ollama API or another OpenAI-compatible service. Start LM Studio for its model list and substitute your installed GGUF file for the remaining commands.

```sh
localbench lab-discover
localbench lab-models --backend lmstudio
localbench lab-info --backend gguf --model "$HOME/Models/Example-8B-Q4_K_M.gguf"
localbench lab --backend gguf --model "$HOME/Models/Example-8B-Q4_K_M.gguf" \
  --suite performance --suite math --kv-types f16,q8_0 --repeat 5
```

Managed MLX and Ollama handle serial single-turn text. Multimedia, embeddings and reranking require compatible services. Tool and agent tasks use simulated functions. An optional model judge receives questions, reference answers and model replies via a local endpoint. Its assessment is advisory except for tasks that explicitly require model judging. A loopback service can log or forward inputs. Check its policies before sharing sensitive data.

See [media preparation](docs/tasks.md#prepare-local-media) for PDF pages, MP4 or MOV frames and WAV transcription scoring.

### Inspect, recover and share

- [Replay, review and transfer](docs/transfer.md) covers importing your own prompts, comparing answers with `--retain-cases`, adding manual notes and restoring a private backup. Raw review is opt-in. Treat exported answers and archives as confidential.
- Audit a full bank with `localbench lab-audit --suite math --json`. Use `lab-calibrate` with real runs for empirical difficulty. The default subset is intended for quick trials.

- **Results.** Use `localbench lab-show RUN_ID --language en --out reports` for offline HTML, CSV and JSON. The app also exports PDF, PNG and share cards. Use `localbench telemetry --json` for a device sample. CPU, GPU, memory, thermals, power and bandwidth depend on available sensors. Missing readings stay unknown.
- **History.** `localbench lab-compare RUN_A RUN_B` compares saved runs on the same device. `localbench lab-resume RUN_ID` keeps completed rows. Add `--retry-rows 1,3` to retry specific unfinished rows, counting from zero. Use `lab-manage archive` or `restore` with run IDs and `lab-history --all` to include archives. Deletion is permanent.
- **Community.** `localbench community list --sync` explicitly reads public GitHub issues. Offline imports also work. The v3 board ranks complete results with matching model and engine fingerprints, quantization and workloads. Legacy, insufficiently documented and flagged entries remain visible without ranks. Optional Ed25519 signatures authenticate content. Results remain self-reported. Opening a prepared issue link sends its fields to GitHub. Publication requires a separate action. The [public board and static API](docs/web.md#english) provide filters, comparisons and downloadable snapshots.

[AI checkup](docs/checkup.md) · [Workspace](docs/workspace.md) · [Lab guide](docs/lab.md#english) · [Backends](docs/endpoints.md#english) · [Tasks and imports](docs/tasks.md#english) · [KV, draft and retrieval experiments](docs/experiments.md#english) · [Telemetry](docs/telemetry.md#english) · [Chips and recommendations](docs/insights.md#english) · [Community](docs/community.md#english)

### Try a classic benchmark

In **Test plan**, click **Load synthetic demo**, **Run preflight**, then **Start now**. Open a result from history to compare individual answers or export an offline report. Choose your interface language under **Settings & diagnostics**.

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
localbench report RUN_ID --formats html,json --language en --out reports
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

Classic history lives in `~/.localbench/history.sqlite3`. Lab history and recovery checkpoints live in `~/.localbench/lab.sqlite3`. Checkup history lives in `checkups.sqlite3` alongside them. Checkpoints may contain dataset paths and service URLs. `lab --preview` opts into live output fragments that may expose private text in your terminal or captured logs. Review model labels and device details before sharing reports. Set `LOCALBENCH_HOME` to choose another directory. Protect the database and plans because they contain local model paths and run metadata. Prompts, raw answers and candidate code are excluded by default. Explicitly opt in with `plan --retain-raw` to save answers locally, then separately use `report --include-raw` for a distinct export containing them. HTML reports have no scripts or external assets.

Append `--json` to a subcommand for machine-readable output. Classic runs emit v2 events. Lab emits one JSON event per line. Exit code 0 means the command succeeded. Code 2 includes paused, blocked and incomplete runs. Stopping Lab returns 130. A wrong answer alone does not cause a process error.

### Integration

Use the [Python SDK and shell completions](docs/sdk.md) for scripted experiments, [public API v2](docs/web.md) for device comparisons and the [submission guide](docs/community.md) for publication. Direct submissions are tied to a public GitHub account. The optional relay requires an operator and separate hosting.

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

See the [macOS build guide](macOS/README.md#english), [design](LocalBench_Design_v0.2_zh-CN.md), [capacity policy](docs/capacity.md) and [protocol and validation record](docs/validation.md). The design and validation notes are in Chinese.

[简体中文 ↓](#简体中文)

---

## 简体中文

LocalBench 在 Apple Silicon 上评测本地 AI 模型。用可重复的任务检查这台 Mac 能运行哪些模型，比较不同推理框架和量化版本的速度、准确率、检索表现与能耗。

### 安装 v0.7.0

**仅适用于 Apple Silicon，需 macOS 15 或更新版本。** 下载 [LocalBench-arm64.dmg](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg) 和同一版本的 [SHA-256 校验文件](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg.sha256)。安装包内含 SwiftUI 客户端、命令行、CPython、psutil、cryptography、llama.cpp b13171、MLX-LM 0.32.2 及其 MLX 依赖，无需另装或配置 Python。

1. 在终端运行 `shasum -a 256 ~/Downloads/LocalBench-arm64.dmg`。将结果中的 64 个字符与 `.sha256` 文件逐一核对。如不一致，请停止安装。
2. 打开 DMG，将 **LocalBench.app** 拖入**应用程序**文件夹。推出磁盘映像，从“应用程序”打开 LocalBench。
3. 本版本采用临时签名，未经 Apple 公证。若 macOS 因无法验证开发者而阻止打开，只有在核对校验值且信任来源后，才可前往**系统设置 → 隐私与安全性 → 仍要打开**。校验值用于确认文件完整性，发布来源需单独核实。

模型权重、Ollama 和 Docker 均需按用途另行准备。演示不依赖这三项。评测不会自动下载模型、拉取容器镜像或修改系统限制。参考模型可主动下载。

也可从项目自有的 Homebrew 仓库安装应用与 CLI。签名与公证情况同上。

```sh
brew tap flamingoff/localbench https://github.com/FLAMINGOFF/LocalBench.git
brew install --cask flamingoff/localbench/localbench
```

### 按需求选择入口

| 我想做什么 | 从这里开始 |
| --- | --- |
| 快速了解本机 | 在首页点击**一键硬件测试**。无需下载模型即可测试 CPU、GPU、注意力和内存。快速模式不计算总分。 |
| 对比两台 Mac | 两台设备使用相同的[固定 Qwen 参考协议](docs/checkup.md)，只比较条件匹配的结果。完整硬件分需要含能效在内的六项测量。符合条件的结果可导出带二维码的 PDF、PNG 凭证，也可保存 JSON 或 HTML。 |
| 选模型或买电脑 | 在**工具箱 → 优化建议**查看兼容性矩阵、性能诊断、选购模拟与独立复测。自行输入购机报价，容量估算和实测吞吐量分开展示。 |
| 测试自己的日常任务 | 在**工具箱 → 题库与插件**生成十类日常工作题组或隐藏答案题组，检查并安装[纯数据插件](docs/sdk.md#简体中文)。这里也可检查中断记录。 |
| 监控长时间运行 | 可切换专注模式、打开实时悬浮窗，或在系统支持时从 macOS 组件库添加 LocalBench 内存快照。桌面组件刷新时间由系统决定。 |

### 第一次运行

在**首页 → 体验合成回放**中无需权重即可试用。**设置与诊断**可选择简体中文、英语、日语或韩语。多项实验从**评测实验室**开始。经典双模型对照、前台校准和定时运行在**测试计划**中。

从源码安装的用户可跳过终端别名设置。下面先预览批量测试，再做两次小型合成评测，最后离线查看选型建议。演示数据不能用于判断本机速度。升级示例假设净成本为 1200，货币单位自定。

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench lab-preview --backend demo --model demo:a --suite prefill --suite decode --batches 1,2,4
localbench lab --backend demo --model demo:a --suite performance --suite stress \
  --contexts 2048,4096 --concurrencies 1,2,4 --repeat 3 --language zh --out reports
localbench lab --backend demo --model demo:a --suite bilingual --suite rag \
  --task-language zh --difficulty medium --limit 3 --repeat 1
localbench lab-history
localbench insights --need coding --context 8192 --upgrade-cost 1200 --language zh --json
```

### 检查本机能力

在**AI 体检与芯片**中使用已安装的 GGUF、MLX 或 Ollama 模型，前台值守运行。8K 基准测试覆盖推理性能、回答质量、长文检索、能源效率、短时稳定性和智能体任务。六项证据齐全才显示总分。功耗读数缺失或后端不支持工具调用时，总分可能留空。可对照上一次同配置的体检。

- `localbench checkup-protocol --json` 查看评分目标和题目指纹，无需加载模型。
- `localbench checkup --probe-context --context 32768` 加载本机模型，低档通过后才逐级提高上下文。请保持前台值守。`--probe-models` 可依次试载其他已安装模型。
- `localbench insights` 为日常对话、写作、编程、推理、长文、视觉、检索增强和多步工具调用初筛模型规模。估算包含示例 F16 KV，实际权重仍须预检。速度和能效变化仅根据可比实测计算，单位增速成本还需提供价格且速度有正增长。

### 给自己的 Mac 选配置

1. 用 `localbench checkup --hardware-only --mode quick` 在没有模型权重的情况下测试 CPU 与 Metal。需要更长测试可选 `standard` 或 `pro`。硬件与模型分开计分，缺失数据留空。
2. 用 `localbench optimize --backend demo --model demo:a --need coding --dry-run` 预览自动调优计划。实测时换成真实模型并去掉 `--dry-run`。用 `--max-p95` 设定延迟上限，单位为秒。
3. 用 `localbench advisor --need coding --language zh --json` 查看历史实测建议。[选型与成本指南](docs/insights.md#简体中文)介绍了如何比较版本、识别性能回退、估算本地电费和 API 支出。

[Mac 工作区](macOS/README.md#简体中文)增加了首页布局、队列优先级、图表缩放、题目编辑与键盘导航。经典与实验室 HTML 报告均可选择 `--language zh`、`en`、`ja` 或 `ko`。部分诊断信息保留原始语言。

### 复现标准测试

```sh
localbench checkup-protocol --standard-reference --json
localbench standard-model --download
localbench checkup --standard-reference --out first-mac.json
localbench compatibility --memory 64 --context 8192 --json
localbench performance-doctor --language zh --json
```

只有显式下载命令会从 Hugging Face 获取固定的 Qwen2.5-0.5B-Instruct Q4_K_M 权重，大小为 491,400,032 字节。也可直接指定内容匹配的本地文件。硬件分由独立固定网络测量。本地百分位仅对比本机同条件历史。证书摘要用于核验内容，无法独立证明设备身份。

### 评测实验室

v0.7 提供 **40 类测试**。[题库指南](docs/tasks.md#简体中文)介绍了额外 96 道日常任务、语义查重、独立答案和 19 个外部评测协议。用 `localbench standards` 查看支持的工作流。官方评测需要相应授权数据与上游工具。

```sh
localbench task-pack daily --out daily
localbench lab --backend demo --model demo:a --suite custom --dataset daily/dataset.jsonl --repeat 1 --limit 0
localbench optimize --backend demo --model demo:a --goal balanced --dry-run
```

`conversation` 分开测首轮与后续对话的延迟，`--auto-concurrency` 自动扫描并发档位。尾延迟分位数需要足够样本，文本片段抖动受服务端缓冲影响。详见[实验室](docs/lab.md#简体中文)、[功耗、MoE 和长测证据](docs/telemetry.md#简体中文)及[配置导出](docs/insights.md#简体中文)。

选择后端，按顺序添加模型，勾选套件后点击**预览工作量**。核对结果行数、总轮数、题量和最低请求数。多步与持续任务可能追加请求。估时需要已有的同配置实测记录。

| 目标 | 操作与指标 |
| --- | --- |
| 独立测速 | `performance` 分开显示首段正文等待、可获得的输入和生成速度及端到端吞吐量。`prefill` 只请求生成一个 token，`decode` 使用短输入。`--repeat` 不计预热。至少两轮有数据时给出均值的 95% 自助法置信区间。 |
| 启动与耐久 | `startup` 测试重新启动的受管后端。`--suite soak --duration 28800 --repeat 1` 可测八小时。长测保留限量样本和请求总数。 |
| 并行负载 | `stress` 和 `mixed` 支持 `--concurrencies 1,2,4`，最大并发 16。`mixed` 交错发起不同负载。`resident` 探测已有服务上明确选中的 2 至 8 个模型。`--batches` 改变并行请求数或向量输入数组大小，GPU 调度由服务决定。 |
| 比较配置 | 重复指定 `--model` 建立队列。用 `--quant-sweep`、`--peer BACKEND=MODEL` 或 `--auto-runtime` 寻找对照，归因前请核对权重与负载。`--contexts` 改变目标输入长度。受管 GGUF 支持 `--kv-types` 和 `--draft`，后者包括无草稿模型基线。 |
| 调整生成 | 可设置 `--temperature`、`--top-p`、`--top-k` 和 `--think`。服务可能忽略不支持的选项。有数据时显示思考 token 计数和 MoE 配置。 |
| 定位瓶颈 | 用 `performance` 组合扫描 `--input-sizes` 和 `--output-sizes`。用 `--suite prefix` 重复测试相同前缀，核对缓存命中证据和吞吐量，单独查看硬件估算值。 |
| 专项能力 | 27 个内置题库共 14,868 题，含 6,894 对中英平行题和 1,080 道英语专项题。可测阅读、推理、代码生成、OCR、工具选择和多步任务等。54 对逐题编写，其余为模板变体。用 `--task-language`、`--difficulty` 筛选带标签的题目。默认使用小样本，`--limit 0` 可运行所选题库全部题目。 |
| 多模态与检索 | 可试视觉 `vision`、文档 `document`、表格 `table`、图表 `chart`、WAV 音调 `audio` 和四张有序帧 `video`。`rag` 比较 BM25、字符三元组与排名融合在本地文档上的检索及引用表现。`embedding` 与 `reranker` 测量 Recall@1、平均倒数排名和速度。 |
| 自备题库 | `--suite custom --dataset examples/sample.jsonl` 可运行[示例](examples/sample.jsonl)。`--format` 另支持 MMLU-Pro、C-Eval、GPQA、LiveCodeBench、BFCL、MTEB 和 DocVQA 等 34 种本地格式。本地判分与官方评测有差异，SWE-bench Verified 支持本地补丁比对、[预测导出与外部报告核对](docs/swe.md#简体中文)。Python 执行判题需隔离的 Docker 环境与 `--judge-image`。 |

实测可选受管 MLX-LM、Ollama、GGUF，或连接本机 LM Studio、llama.cpp、oMLX、Ollama API 和其他 OpenAI 兼容服务。查询 LM Studio 模型列表需先启动服务，其余命令请换成本机已有的 GGUF 路径。

```sh
localbench lab-discover
localbench lab-models --backend lmstudio
localbench lab-info --backend gguf --model "$HOME/Models/Example-8B-Q4_K_M.gguf"
localbench lab --backend gguf --model "$HOME/Models/Example-8B-Q4_K_M.gguf" \
  --suite performance --suite math --kv-types f16,q8_0 --repeat 5
```

受管 MLX 与 Ollama 支持串行单轮文本。多媒体、向量与重排需要相应的兼容服务。工具与智能体任务使用模拟函数。可选的模型评委会通过本机接口收到题目、参考答案和模型回答。除明确要求模型判分的任务外，评委意见仅作参考。本机服务可能记录或转发输入，发送敏感内容前请先确认服务设置。

[本地媒体指南](docs/tasks.md#准备本地媒体)介绍了 PDF 转图、MP4 或 MOV 抽帧和 WAV 听写评分。

### 查看、恢复与分享

- [回放、复核与迁移](docs/transfer.md#简体中文)介绍如何导入自己的多轮对话，用 `--retain-cases` 保留答卷、并排比较、人工标注和恢复备份。默认关闭原文留存。导出的原文和备份可能含敏感数据。
- 用 `localbench lab-audit --suite math --json` 审计完整题库。`lab-calibrate` 可用真实运行结果校准难度。默认小样本适合快速试用。

- **结果**　用 `localbench lab-show RUN_ID --language zh --out reports` 导出离线 HTML、CSV 和 JSON。客户端还支持 PDF、PNG 和分享卡。`localbench telemetry --json` 查看一次设备采样。CPU、GPU、内存、温度、功耗与带宽依赖设备和传感器，缺失读数保留为未知。
- **历史**　`localbench lab-compare RUN_A RUN_B` 比较同设备的历史记录。`localbench lab-resume RUN_ID` 保留已完成行，附加 `--retry-rows 1,3` 重试指定的未完成行，行号从零开始。`lab-manage archive` 或 `restore` 配合运行编号可以归档或恢复。`lab-history --all` 包含已归档记录。删除操作不可撤销。
- **社区**　`localbench community list --sync` 主动读取 GitHub 公开议题，也可离线导入。v3 榜单要求模型和引擎指纹、量化与工作量匹配。旧版、证据不足及异常待复核的记录仅展示。可选 Ed25519 签名用于验证内容，成绩仍由用户自报。打开预填链接会把相应字段发送给 GitHub，公开发布需另行提交。[公开榜单和静态 API](docs/web.md#简体中文) 提供筛选、对比及快照下载。

[AI 体检](docs/checkup.md) · [工作区](docs/workspace.md) · [实验室指南](docs/lab.md#简体中文) · [后端配置](docs/endpoints.md#简体中文) · [题库与导入](docs/tasks.md#简体中文) · [KV、推测解码与检索实验](docs/experiments.md#简体中文) · [设备遥测](docs/telemetry.md#简体中文) · [芯片与模型建议](docs/insights.md#简体中文) · [社区榜单](docs/community.md#简体中文)

### 经典测试演示

在**测试计划**中依次点击**载入合成示例**、**生成预检清单**、**立即开始**。在历史记录中选择结果，可查看同题判定依据或导出离线报告。可在**设置与诊断**切换界面语言。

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

经典历史存放在 `~/.localbench/history.sqlite3`，实验室历史与恢复记录存放在 `~/.localbench/lab.sqlite3`，可用 `LOCALBENCH_HOME` 更换目录。体检记录位于同目录的 `checkups.sqlite3`。恢复记录可能包含题库路径和服务地址。`lab --preview` 主动开启运行时输出片段，终端或捕获的日志可能包含敏感文本。分享报告前请检查模型名称和设备信息。数据库和计划包含本地模型路径及运行信息，请妥善保管。默认不存提示词、回答原文或候选源码。需回看时用 `plan --retain-raw` 主动保留回答，再用 `report --include-raw` 单独导出。含原文的报告使用不同文件名。HTML 无脚本、无外部资源。

各子命令可在末尾加 `--json`。经典运行逐行刷新 v2 事件，实验室逐行输出 JSON 事件。退出码 0 表示命令成功，2 包括暂停、被阻止或未完成。实验室手动停止返回 130。单题答错不会导致进程报错。

### 开发与集成

[Python SDK 和命令补全](docs/sdk.md#简体中文)适用于批量实验。[公开 API v2](docs/web.md#简体中文)可查询设备对比。请先阅读[投稿说明](docs/community.md#简体中文)，直投会显示 GitHub 账号。可选私有中转队列需要单独部署和维护。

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

## License and maintenance / 许可与维护

[MIT](LICENSE) covers the original LocalBench code. Bundled components and imported datasets retain their own licenses.
LocalBench 原创代码采用 [MIT 许可证](LICENSE)。随包组件和外部数据集沿用各自许可。

[Privacy / 隐私](PRIVACY.md) · [Verify a release / 验证安装包](docs/distribution.md) · [Changelog / 更新记录](CHANGELOG.md) · [Security / 安全说明](SECURITY.md) · [Validation / 验证范围](docs/validation.md)

## Contributors

[FLAMINGOFF](https://github.com/FLAMINGOFF)
