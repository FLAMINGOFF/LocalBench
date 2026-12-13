# LocalBench for macOS

[English](#english) · [简体中文](#简体中文) · [Project guide / 项目指南](../README.md)

**[Download LocalBench-arm64.dmg / 下载 macOS 安装包](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg)** · [SHA-256](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg.sha256) · [Releases / 历史版本](https://github.com/FLAMINGOFF/LocalBench/releases)

[Public leaderboard / 公开榜单](https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site) · [Scores API / 成绩数据](https://raw.githubusercontent.com/FLAMINGOFF/LocalBench/board-data/api/v1/scores.json) · [API guide / 接口说明](../docs/web.md)

| Home / 首页 | Synthetic walkthrough / 合成回放演示 |
| --- | --- |
| ![LocalBench for macOS](../docs/screenshots/home.png) | ![Native app walkthrough using synthetic data](../docs/screenshots/walkthrough.gif) |

## English

### Install v0.7.0

The DMG is for **Apple Silicon Macs running macOS 15 or later**. It bundles the SwiftUI app, CLI, CPython, psutil, cryptography, llama.cpp b13171, MLX-LM 0.32.2 and its MLX dependencies. You can run the demo without installing Python, Xcode, a model or a container service.

1. Download the disk image and checksum above. In Terminal, run `shasum -a 256 ~/Downloads/LocalBench-arm64.dmg`. Compare the entire 64-character result with the checksum from the same release. If they differ, stop.
2. Open the disk image and drag **LocalBench.app** into **Applications**. Eject the image, then launch LocalBench from Applications.
3. This build is ad hoc signed and has not been notarized by Apple. If macOS blocks the first launch because it cannot verify the developer, use **System Settings → Privacy & Security → Open Anyway** only after checking the checksum and confirming that you trust the source. The checksum confirms file integrity. Verify the release source separately.

### Test your Mac without a model

1. Open **Home → Quick hardware test**. This free local test uses the bundled hardware helper. It checks memory copy, CPU, GPU and attention without downloading weights. Keep the app open for the few seconds it takes. A blocked or incomplete test explains missing measurements.
2. **Home** shows the last completed checkup on the detected chip. Quick reports individual subscores. The ring names the available score and stays empty before the first measurement. **Recent activity** opens the original reports. Choose **Expert** to add memory budgets, storage and classic controls. The chip illustration is a schematic.
3. **Settings & diagnostics → Dashboard & appearance** controls System, Light and Dark themes. Open the **Floating monitor** from Home or the menu bar to keep a movable panel visible across desktops while LocalBench is running. CPU, GPU and memory counters refresh every two seconds in visible monitoring views. The memory estimate includes active, wired and compressed pages. An unavailable reading appears as —. These mini charts keep the last minute in memory.
4. During a run, choose **Focus view** (⌥⌘F) and **Toggle full screen**. Escape returns to details. Closing the floating panel leaves the test running.

### Explore the app

Start at **Home → Try synthetic replay** without weights, or choose **Scan once** to look for local models and loopback services. Save frequently used models as favorites and reuse local presets. Under **Settings & diagnostics**, choose English, Simplified Chinese, Japanese or Korean, enable menu bar status and local notifications, or check for updates. An optional GitHub download verifies the DMG checksum. With this ad hoc build, drag the verified app into Applications to replace your copy.

| Shortcut | Destination |
| --- | --- |
| ⌘1 / ⌘2 / ⌘3 | Home, Lab setup, Lab history |
| ⌘4 / ⌘5 | Checkup & chips, classic Test plan |
| ⌘6 / ⌘K | Toolbox, command palette |
| ⇧⌘E / ⌥⌘P | Dataset editor, pause or resume a Lab queue |
| ⌘O / ⌘, | Open a Lab report, Settings & diagnostics |
| ⌘. | Stop the active test |

### Checkup & chips

1. Choose **Run AI checkup** with an installed GGUF file, MLX folder or Ollama tag. Automatic selection starts with the smallest recognized local weights. Stay in the foreground. Optional probes try progressively larger windows or additional models, one at a time. The highest passing tier is a lower bound on capacity.
2. Read the six protocol scores for inference, quality, long context, energy, short-run stability and agent tasks. The total requires complete evidence. Unsupported tools or missing power readings can leave some scores blank. Check regression alerts against previous matching runs.
3. In **Advice & upgrades**, select your use case and context. Estimates use ideal weights and an illustrative F16 KV cache. Preflight actual files before loading. Upgrade comparisons need matching observations. Enter the net upgrade price to see cost per additional token/s for positive speed gains. **Hardware**, **Chip comparison** and **History** distinguish local measurements, reviewed records and self-reports.

### Reference model and certificates

- Under **Checkup & chips**, Standard mode can use a fixed Qwen2.5 0.5B Q4_K_M reference model. Choose a local GGUF or explicitly approve a roughly 491 MB download from Hugging Face. The CLI checks its exact byte count and SHA-256. The reference uses portable tool calls. Optional context exploration tests installed models up to your selected limit. A successful tier is a lower bound. Core ML can target the CPU and Neural Engine, but macOS may fall back to CPU.
- Select **Standard** or **Pro** with hardware included. A hardware certificate requires six supported scores and continuous power readings. The app does not issue a certificate from a quick test. Select **Create certificate** on an eligible result to render a PNG or PDF card and save the HTML and JSON evidence. The percentile requires enough matching earlier local measurements and does not rank your device against other people.
- Choose **Verify JSON** or use the command palette (⌘K) to check a certificate. The verifier compares the digest and recomputes the scores. External evidence cannot establish ownership. The QR opens a web verification page with the digest. A local `localbench://certificate/<64 lowercase hexadecimal characters>` link checks the corresponding local archive. Inspect chip, memory, date and other metadata before sharing.

### Benchmark Lab

1. Open **New run**. Select a managed model or a trusted local API. The DMG runs GGUF files using llama.cpp. Existing servers control their own logging and network access.
2. Add models in order and select suites. Compare startup, prefill, decoding, mixed and concurrent workloads, sustained runs, context tiers and runtimes. Try GGUF cache precision and speculative decoding with compatible files. Choose batches, sampling settings and thinking requests where supported. Real services control internal scheduling and may ignore unsupported parameters.
3. Filter skill tests by language or difficulty, import licensed local data or try retrieval and multimodal tasks. The audio diagnostic uses WAV tones and the video test uses ordered images. The optional local judge receives questions, reference answers and generated text. Check the endpoint before enabling it.
4. Click **Preview workload**. Review rows, rounds, cases, request counts and any history-based time estimates. Multi-step and endurance suites may send extra requests. Monitor progress, device readings and timing charts as data becomes available. **Show live model output** can expose sensitive text. If you opt into sleep after success, you have 60 seconds to cancel.
5. In **History**, filter by backend or status, hide demos and select saved runs to compare, archive or restore. Deletion is permanent. **Resume unfinished run** keeps completed rows. Where supported, retry only selected rows. Keep synthetic and real comparisons separate.
6. In **Results**, compare charts and inspect saved reports. Export HTML, JSON and CSV from local history, save PDF or PNG, or preview and copy a share card.
7. **Community** supports offline imports and explicit GitHub sync. Only eligible real performance rows can be shared. Review the local JSON, optionally sign with a dedicated Ed25519 key and check what will be public. Opening a prepared issue link sends its fields to GitHub. Publishing is a separate action. Signatures authenticate content. Scores remain self-reported. The [public board and API](../docs/web.md) use published snapshots.

[AI checkup](../docs/checkup.md) · [Workspace](../docs/workspace.md) · [Lab guide](../docs/lab.md#english) · [Backends](../docs/endpoints.md#english) · [Tasks and imports](../docs/tasks.md#english) · [KV, draft and retrieval experiments](../docs/experiments.md#english) · [Telemetry](../docs/telemetry.md#english) · [Chips and recommendations](../docs/insights.md#english) · [Community](../docs/community.md#english)

### Customize your workflow

- In **Home → Customize**, hide or reorder cards by dragging their handles or using the arrow buttons. In **Settings & diagnostics**, you can prevent idle sleep during runs, wake the display on completion and select a power source for Lab tests. Closing the lid or putting the Mac to sleep can still interrupt a run. Peak bandwidth and compute inputs support estimates on compatible models.
- Drop GGUF files or MLX folders into **Benchmark Lab**. Drag the handles or use the arrows to reorder models. Priority moves a model ahead of or behind the normal queue. Pausing or skipping takes effect at the next interruptible point. Select multiple input and output lengths for supported tests, compare prompt prefix reuse, or use Pass@k for repeated graded tasks. Additional judges receive the same prompts, references and answers.
- Open **Dataset editor** to build a local JSONL bank or edit a supported copy of up to 256 questions. Enter the rubric and reference. Drop up to four PNG/JPEG images or one WAV, PDF or video file. Choose a PDF page or sample two to four video frames. **Save and use** validates the dataset and creates a separate folder. Keep its media files alongside the JSONL file.
- To inspect a chart, click it and use the zoom slider. Hover or step through samples, or drag a range for minimum, mean and maximum readings. The sample snapshot stays fixed. Model filters affect comparison and detail rows. Exports include the full report.
- **Toolbox** groups optimization, answer review and data tools. Enable local retention explicitly before running if you want to compare written answers. Manual review preserves original scores. Check all redacted prompts before replaying personal workloads. Backups can contain private text and are unencrypted. Restore only your own trusted archives into a fresh directory.
- For **SWE-bench Verified**, select the custom suite alone, one real model, one configuration and one repeat. Save predictions to a new file. Treat generated code as untrusted. After using the external official harness, select the predictions and result file to verify IDs and counts. Compare the SHA-256 digest with your original run.

### Run your first comparison

Open **Test plan → New test** and click **Load synthetic demo** to try two simulated models. For real inference, supply existing MLX-LM weights via **Local folder**, or install Ollama and select an installed tag under **Discovered**. The optional Python questions require local Docker and an installed Linux Python image pinned by digest.

1. Select **Quick check**, **Daily comparison** or **Large model validation**. Large model validation lets you choose retrieval tiers, the sustained test target and optional same-document timing. Expand **Thresholds, review & retention** to set goals, seeds, sampling, a measured capacity profile or answer retention.
2. Click **Run preflight** or press ⇧⌘P. Expand each tier to review the memory budget, estimated peak and missing evidence. Editing a setting invalidates the preview. Preflight cannot guarantee safety.
3. Choose **Start now** for a supervised run. Higher-risk plans permit foreground calibration only when eligible. **Schedule one overnight window** requires every selected tier to pass the unattended checks. Keep LocalBench open and your Mac awake. Missed windows are skipped.
4. Use **Pause and save** to send SIGINT or **Stop test** to send SIGTERM. Quitting during a run asks the CLI to pause and waits for it to finish. Use **Resume pending tasks** in an eligible history entry to continue. Interrupted short and sustained tests restart as full rounds.
5. Open a run in the sidebar to compare the same questions, view offline HTML, export HTML and JSON or repeat with the same or a different seed. The demo uses a virtual clock. It cannot establish the memory capacity or speed of your Mac.

### CLI, files and privacy

The app launches the CLI with `Process` and reads JSON and line-delimited events. The CLI owns SQLite writes and scoring. The sidebar shows **Bundled CLI** when the bundled tool is active. For optional Terminal access, set an alias for the current session.

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench doctor
localbench models list
localbench checkup-protocol --json
localbench lab-preview --backend demo --model demo:a --suite performance --suite math --language en
localbench lab --backend demo --model demo:a --suite performance --suite math --language en --out reports
localbench lab-history
```

If you previously selected another executable, the sidebar menu’s **Restore default CLI** restores the default. For source builds, use **Choose CLI…** and press ⇧⌘G to enter the full path to a trusted `localbench` executable. Finder does not automatically inherit temporary environment variables from Terminal.

| Data | Default location |
| --- | --- |
| App plans and generated reports | `~/Library/Application Support/LocalBench/Plans/` and `Reports/` |
| Shared CLI and app history | `~/.localbench/history.sqlite3` + `~/.localbench/lab.sqlite3` + `~/.localbench/checkups.sqlite3`, configurable with `LOCALBENCH_HOME` |

In **Settings & diagnostics**, export a local diagnostics summary or locate crash reports. Check files before sending them to anyone. Plans, presets and history may contain model paths, dataset paths and service URLs. Review model names and device details before sharing exports. Saving raw Classic answers locally requires an explicit opt-in before planning. To export those answers, use `localbench report RUN_ID --include-raw` separately. See the [CLI and model guide](../README.md#english) for settings and isolation limits.

### Develop and test from source

Use a fresh Terminal session in the repository root with Swift 5.9 or later and Python 3.11 or later. Install `python -m pip install '.[mlx]'` in the environment if you need real MLX-LM inference.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
swift run --package-path macOS LocalBench
```

Run `./macOS/build-app.sh` to build the development GUI at `macOS/.build/LocalBench.app`. This bundle contains only the SwiftUI client. Select the separately installed `.venv/bin/localbench` in the sidebar if needed.

Run the Swift tests from the same environment.

```sh
swift test --package-path macOS
LOCALBENCH_CLI="$(command -v localbench)" LOCALBENCH_HOME="$(mktemp -d)" swift test --package-path macOS
```

The second command enables integration tests with isolated history. It checks request counts, report denominators, events and paired questions using synthetic data. Real hardware and model checks are tracked separately in the [validation guide](../docs/validation.md).

### Build a self-contained DMG

On an Apple Silicon Mac running macOS 15 or later, install the Xcode command-line tools and `zstd`. From the repository root, run the packaging script with network access to fetch the runtime and dependencies.

```sh
./macOS/build-dmg.sh
```

The script writes `dist/LocalBench-arm64.dmg` and `dist/LocalBench-arm64.dmg.sha256`. The packaged app includes the CLI and Python runtime. It can run offline without the build tools or a virtual environment.

[简体中文 ↓](#简体中文)

---

## 简体中文

### 安装 v0.7.0

DMG 仅适用于 **Apple Silicon Mac，需 macOS 15 或更新版本**。安装包包含 SwiftUI 客户端、命令行、CPython、psutil、cryptography、llama.cpp b13171、MLX-LM 0.32.2 及其 MLX 依赖。运行演示无需另装 Python、Xcode、模型或容器服务。

1. 下载 [LocalBench-arm64.dmg](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg) 和同一版本的 [SHA-256 校验文件](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg.sha256)。在终端执行 `shasum -a 256 ~/Downloads/LocalBench-arm64.dmg`，逐一核对校验值的 64 个字符。如不一致，请停止安装。
2. 打开磁盘映像，将 **LocalBench.app** 拖入**应用程序**文件夹。推出磁盘映像，从“应用程序”打开 LocalBench。
3. 本版本采用临时签名，未经 Apple 公证。首次启动时，若 macOS 因无法验证开发者而阻止打开，只有在核对校验值且信任来源后，才可前往**系统设置 → 隐私与安全性 → 仍要打开**。校验值用于确认文件完整性，发布来源需单独核实。

### 不装模型，先测本机

1. 进入**首页 → 一键硬件测试**。免费测试调用内置硬件工具，在本机测量内存复制、CPU、GPU 与注意力运算，无需下载模型。请保持应用打开数秒。若测试受阻或缺少证据，结果页会列出原因。
2. 工作台显示与当前芯片匹配的最近一次已完成体检。快速模式只显示单项分，圆环标明评分项目，没有测量记录时留空。点击**近期变化**中的记录可打开原始报告。切至**专家**模式可查看内存预算、剩余存储和经典测试入口。芯片图仅为示意。
3. **设置与诊断 → 工作台与外观**支持跟随系统、浅色和深色。可从首页或菜单栏打开**桌面悬浮窗**，拖到合适位置。应用运行时，悬浮窗可以跨桌面显示。实时监测视图每两秒读取 CPU、GPU 和内存计数器，内存估算包含活跃、锁定和压缩页。缺失值显示为 —。小图表仅在内存中保存最近一分钟的读数。
4. 评测时可打开**专注视图**（⌥⌘F），再点**切换全屏**。按 Esc 返回详情。关闭悬浮窗不会停止测试。

### 熟悉客户端

无需模型即可从**首页 → 体验合成回放**开始。点击**检测一次**可查找本机模型和回环服务。可收藏常用模型，保存和复用本地预设。在**设置与诊断**中选择简体中文、英语、日语或韩语，设置菜单栏状态和完成通知，或检查更新。主动从 GitHub 下载更新时会校验 DMG 摘要。当前版本采用临时签名，核验后请将应用拖到“应用程序”替换原版本。

| 快捷键 | 功能 |
| --- | --- |
| ⌘1 / ⌘2 / ⌘3 | 首页、新建评测、本地历史 |
| ⌘4 / ⌘5 | AI 体检与芯片、经典测试计划 |
| ⌘6 / ⌘K | 工具箱、命令面板 |
| ⇧⌘E / ⌥⌘P | 题集编辑器、暂停或继续实验室队列 |
| ⌘O / ⌘, | 打开实验室报告、设置与诊断 |
| ⌘. | 停止当前测试 |

### AI 体检与芯片

1. 点击**一键 AI 体检**，使用本机已有的 GGUF 文件、MLX 目录或 Ollama 标签。自动模式从可识别的最小权重开始。请保持前台值守。可选探测会逐级提高上下文，或依次试载其他模型。最高通过档仅为本轮确认的容量下界。
2. 查看推理、质量、长上下文、能效、短时稳定性与智能体六项协议分数。证据齐全才计算总分。后端不支持工具或功耗读数缺失时，部分分数可能留空。可对照上一次同配置结果查看回退提示。
3. 在**推荐与升级**中选择用途和上下文。估算采用理想权重和示例 F16 KV 缓存。加载前仍需按实际文件预检。升级测算需要匹配的实测记录，输入升级净成本且速度有正增量后才显示每新增 token/s 的成本。**硬件数据库**、**芯片对比**与**历史趋势**区分本机实测、已复核和社区自报。

### 参考模型与凭证

- **AI 体检与芯片**的标准模式可选固定参考模型 Qwen2.5 0.5B Q4_K_M。选择本地 GGUF，或确认后从 Hugging Face 下载约 491 MB 的模型文件。命令行核对字节数和 SHA-256。参考模式使用文本工具协议。可选择为已安装模型逐档探测上下文上限，最高通过档仅是已验证的下界。Core ML 可指定 CPU 与神经网络引擎为计算目标，系统可能回退到 CPU。
- 选择**标准**或**专业**模式并包含硬件测试。只有六项硬件得分和连续功耗数据齐全时才能创建凭证。快速测试不生成凭证。在符合条件的结果中选择**创建凭证**，可保存 PNG 或 PDF 卡片并导出 HTML 和 JSON 证据。百分位依据同组本机历史计算，仅在可比样本充足时显示。
- 点击**核验 JSON**或按 ⌘K 搜索核验功能，可比对文件摘要并复算成绩。外部文件不能证明设备归属。二维码指向带摘要的在线核验页。可使用 `localbench://certificate/<64 位小写十六进制摘要>` 在本机归档中核验。分享前请检查芯片、内存、日期等信息。

### 评测实验室

1. 打开**新建评测**，选择受管模型或可信本机接口。DMG 内置 llama.cpp，可运行 GGUF 文件。已有服务的日志和联网策略由服务自行管理。
2. 按顺序添加模型并选择套件。可比较启动、预填充、解码、混合与并发负载、持续运行、上下文档位和推理框架。兼容的 GGUF 文件还可测试缓存精度和推测解码。按后端支持情况设置批量、采样和思考请求。服务自行调度，可能忽略不支持的参数。
3. 按语言或难度筛选专项题，导入有使用许可的本地题库，也可测试检索和多模态。音频题使用 WAV 音调，视频题使用有序图像。可选的本机模型评委会收到题目、参考答案和生成文本，启用前请检查接口。
4. 点击**预览工作量**，核对行数、总轮数、题量、请求数和可用的历史估时。多步和持续任务可能追加请求。运行时跟踪进度、设备读数与耗时图表。**运行时显示模型输出**可能暴露敏感内容。若主动选择成功后让 Mac 睡眠，可在 60 秒倒计时内取消。
5. 在**本地历史**按后端和状态筛选，隐藏合成数据，选择多条记录进行对比、归档或恢复。删除操作不可撤销。**继续未完成的评测**会保留已完成行，支持时也可只重试选定行。合成与实测须分开比较。
6. 在**对比结果**查看图表和已保存的报告。可从本机记录导出 HTML、JSON 和 CSV，保存 PDF 或 PNG，或预览并复制分享卡。
7. **社区榜单**支持离线导入和主动同步 GitHub。只有满足条件的实机性能测试行可分享。先检查本机 JSON，可选独立的 Ed25519 密钥签名。打开预填链接会把相应字段发送给 GitHub，公开发布需另行提交。签名用于验证内容，成绩仍由用户自报。[公开榜单及 API](../docs/web.md) 使用已发布的快照。

[AI 体检](../docs/checkup.md) · [工作区](../docs/workspace.md) · [实验室指南](../docs/lab.md#简体中文) · [后端配置](../docs/endpoints.md#简体中文) · [题库与导入](../docs/tasks.md#简体中文) · [KV、推测解码与检索实验](../docs/experiments.md#简体中文) · [设备遥测](../docs/telemetry.md#简体中文) · [芯片与模型建议](../docs/insights.md#简体中文) · [社区榜单](../docs/community.md#简体中文)

### 自定义工作流程

- 在**首页 → 自定义**隐藏卡片，拖动手柄或使用箭头排序。在**设置与诊断**中可防止测试期间自动睡眠、结束后唤醒显示器、指定实验室测试使用的供电方式。合盖或让 Mac 进入睡眠仍可能中断运行。手动输入的峰值带宽和算力只用于支持的模型估算。
- 将 GGUF 文件或 MLX 目录拖入**评测实验室**。拖动手柄或用箭头改变模型顺序。设置优先级可将模型排在普通队列的前面或后面。暂停或跳过会在下个可中断位置生效。可为支持的套件设置多档输入输出长度、对比前缀缓存复用，或为重复作答的评分任务启用 Pass@k。额外评委也会接收问题、参考答案和回答。
- 打开**题集编辑器**创建本地 JSONL 题集，或编辑现有题集的副本，最多 256 题。选择评分方式、填写参考答案，可拖入最多四张 PNG/JPEG 图片，或单个 WAV、PDF、视频文件。PDF 可指定页码，视频可抽取二至四帧。**保存并使用**会验证题集并新建独立文件夹。移动时应保留媒体文件与 JSONL 的相对位置。
- 点击曲线后可缩放，悬停或逐点查看读数，拖选区间查看最小值、均值和最大值。打开的曲线是固定快照。模型过滤仅影响对比和详情行，导出包含完整报告。
- **工具箱**提供优化建议、回答复核和数据工具。如需比较答题原文，请在运行前主动勾选本地留存。手工复核保留原始分数。回放个人工作负载前，请完整检查脱敏后的题目。备份未经加密，可能含敏感原文。请只将自己信任的备份还原到新目录。
- 导出 **SWE-bench Verified** 预测时，仅选择自定义题集、一个真实模型、一组配置和一次重复。请保存至新文件，切勿直接运行生成的补丁。使用外部官方工具评测后，可选择预测与结果文件核对编号和数量，并将 SHA-256 摘要与原报告比对。

### 第一次对比

在**测试计划 → 新建测试**页面点击**载入合成示例**，即可体验双模型对比。若需实测，用**本地目录**选择已有的 MLX-LM 模型权重，或安装 Ollama 后在**已发现**中选择本机已有的模型标签。加测 Python 题需要本机 Docker 和已安装、按摘要锁定的 Linux Python 镜像。

1. 选择**快速检查**、**日常对比**或**大模型验证**。大模型验证可选择检索档位、持续测试目标档及同文档测速。展开**门槛、复核与数据保留**可设置目标、种子、采样、容量测量表和回答留存。
2. 点**生成预检清单**或按 ⇧⌘P。展开各档，核对内存预算、预计峰值和缺失证据。修改设置后需重新预检。预检不能保证安全。
3. 有人值守时点**立即开始**。风险较高的计划只有符合条件时才允许前台校准。所有选中档位均符合无人值守条件后，才可**安排一次夜间窗口**。请保持应用运行、电脑清醒。错过窗口不补跑。
4. **暂停并保存**发送 SIGINT，**停止测试**发送 SIGTERM。运行中退出应用时，客户端先请求命令行暂停并等待其处理完毕。符合恢复条件的历史记录中可点**恢复未派发任务**。中断的短测和持续测试将另开整轮。
5. 从侧栏打开运行记录，可比较同题结果、打开离线 HTML、导出 HTML 与 JSON，或按原种子复测、换种子扩样。演示使用虚拟时钟，不能据此判断本机承载能力或速度。

### 命令行、文件与隐私

客户端通过 `Process` 启动命令行并读取 JSON 与逐行事件。SQLite 写入和计分均由命令行负责。使用内置工具时，侧栏显示**使用内置命令行**。如需在终端调用，可为当前会话设置别名。

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench doctor
localbench models list
localbench checkup-protocol --json
localbench lab-preview --backend demo --model demo:a --suite performance --suite math
localbench lab --backend demo --model demo:a --suite performance --suite math --out reports
localbench lab-history
```

若以前手动指定过其他程序，可从侧栏菜单点击**恢复默认命令行**。从源码运行时，可点**选择命令行程序…**，按 ⇧⌘G 输入可信 `localbench` 程序的完整路径。通过 Finder 启动时不会自动继承终端中临时设置的环境变量。

| 数据 | 默认位置 |
| --- | --- |
| 客户端计划与生成的报告 | `~/Library/Application Support/LocalBench/` 下的 `Plans/` 和 `Reports/` |
| 客户端与命令行共用的历史记录 | `~/.localbench/history.sqlite3` + `~/.localbench/lab.sqlite3` + `~/.localbench/checkups.sqlite3`，可用 `LOCALBENCH_HOME` 更改目录 |

在**设置与诊断**可导出本地诊断摘要或查找崩溃报告。对外发送前请检查文件。计划、预设和历史可能包含模型路径、题库路径与服务地址。分享报告前请检查模型名称和设备信息。经典测试若需留存回答，请在生成计划前主动开启原文留存。含原文的导出还需单独执行 `localbench report RUN_ID --include-raw`。配置选项和隔离限制见[命令行与模型指南](../README.md#简体中文)。

### 从源码开发与测试

在新终端中进入仓库根目录，使用 Swift 5.9 或更新版本、Python 3.11 或更新版本。若要实测 MLX-LM，请在虚拟环境中另行执行 `python -m pip install '.[mlx]'`。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
swift run --package-path macOS LocalBench
```

运行 `./macOS/build-app.sh` 可在 `macOS/.build/LocalBench.app` 生成仅含 SwiftUI 客户端的开发版应用。如有需要，请从侧栏选择另行安装的 `.venv/bin/localbench`。

在同一环境中运行 Swift 测试。

```sh
swift test --package-path macOS
LOCALBENCH_CLI="$(command -v localbench)" LOCALBENCH_HOME="$(mktemp -d)" swift test --package-path macOS
```

第二条命令使用独立的历史目录启用集成测试，通过合成数据检查请求总数、报告分母、事件和同题配对。实机及实际模型的验收另见[验证指南](../docs/validation.md)。

### 构建内置运行环境的 DMG

使用运行 macOS 15 或更新版本的 Apple Silicon Mac，安装 Xcode 命令行工具和 `zstd`。在仓库根目录运行打包脚本，构建期间需联网获取运行环境及依赖。

```sh
./macOS/build-dmg.sh
```

脚本生成 `dist/LocalBench-arm64.dmg` 和 `dist/LocalBench-arm64.dmg.sha256`。安装后的应用包含命令行和 Python 运行环境，可离线运行，无需构建工具或虚拟环境。

[English ↑](#english)
