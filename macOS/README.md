# LocalBench for macOS

[English](#english) · [简体中文](#简体中文) · [Project guide / 项目指南](../README.md)

**[Download LocalBench-arm64.dmg / 下载 macOS 安装包](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg)** · [SHA-256](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg.sha256) · [Releases / 历史版本](https://github.com/FLAMINGOFF/LocalBench/releases)

## English

### Install v0.3.0

The DMG is for **Apple Silicon Macs running macOS 15 or later**. It bundles the SwiftUI app, CLI, CPython, psutil, MLX-LM 0.32.2 and its MLX dependencies. You can run the demo without installing Python, Xcode, a model or a container service.

1. Download the disk image and checksum above. In Terminal, run `shasum -a 256 ~/Downloads/LocalBench-arm64.dmg`. Compare the entire 64-character result with the checksum from the same release. If they differ, stop.
2. Open the disk image and drag **LocalBench.app** into **Applications**. Eject the image, then launch LocalBench from Applications.
3. This build is ad hoc signed and has not been notarized by Apple. If macOS blocks the first launch because it cannot verify the developer, use **System Settings → Privacy & Security → Open Anyway** only after checking the checksum and confirming that you trust the source. The checksum confirms file integrity. Verify the release source separately.

### Benchmark Lab

Choose **评测实验室 → 新建评测**. Select a backend, add one or more models and choose the suites. Start with the demo to explore **对比结果** and **本地历史** without weights. Use **社区榜单** for voluntary local imports or explicit GitHub sync. Review the [Lab guide](../docs/lab.md#english) before sharing data. The DMG includes the pinned llama.cpp b13171 server for local GGUF files. Existing API servers remain under your control.

### Run your first comparison

The interface currently uses Chinese labels. Open **新建测试** (New test) and click **载入合成示例** (Load demo) to try two simulated models. For real inference, supply existing MLX-LM weights via **本地目录** (Local folder), or install Ollama and select an installed tag under **已发现** (Discovered). The optional Python questions require local Docker and an installed Linux Python image pinned by digest.

1. Select **快速检查** (Quick), **日常对比** (Standard) or **大模型验证** (Studio). Studio lets you choose retrieval tiers, the sustained test target and optional same-document timing. Expand **门槛、复核与数据保留** to set goals, seeds, sampling, a measured capacity profile or answer retention.
2. Click **生成预检清单** (Preflight) or press ⇧⌘P. Expand each tier to review the memory budget, estimated peak and missing evidence. Editing a setting invalidates the preview. Preflight cannot guarantee safety.
3. Choose **立即开始** (Start) for a supervised run. Higher-risk plans permit foreground calibration only when eligible. **安排一次夜间窗口** (Schedule once) requires every selected tier to pass the unattended checks. Keep LocalBench open and your Mac awake. Missed windows are skipped.
4. Use **暂停并保存** (Pause and save) to send SIGINT or **停止测试** (Stop) to send SIGTERM. Quitting during a run asks the CLI to pause and waits for it to finish. Use **恢复未派发任务** in an eligible history entry to continue. Interrupted short and sustained tests restart as full rounds.
5. Open a run in the sidebar to compare the same questions, view offline HTML, export HTML and JSON or repeat with the same or a different seed. The demo uses a virtual clock. It cannot establish the memory capacity or speed of your Mac.

### CLI, files and privacy

The app launches the CLI with `Process` and reads JSON and line-delimited events. The CLI owns SQLite writes and scoring. The sidebar shows **使用内置命令行** when the bundled tool is active. For optional Terminal access, set an alias for the current session.

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench doctor
localbench models list
```

If you previously selected another executable, the sidebar menu’s **恢复默认命令行** restores the default. For source builds, use **选择命令行程序…** and press ⇧⌘G to enter the full path to a trusted `localbench` executable. Finder does not automatically inherit temporary environment variables from Terminal.

| Data | Default location |
| --- | --- |
| App plans and generated reports | `~/Library/Application Support/LocalBench/Plans/` and `Reports/` |
| Shared CLI and app history | `~/.localbench/history.sqlite3`, configurable with `LOCALBENCH_HOME` |

Plans and history include model paths. The app always exports redacted reports. Saving raw answers locally requires an explicit opt-in before planning. To export those answers, use `localbench report RUN_ID --include-raw` separately. See the [CLI and model guide](../README.md#english) for settings and isolation limits.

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

### 安装 v0.3.0

DMG 仅适用于 **Apple Silicon Mac，需 macOS 15 或更新版本**。安装包包含 SwiftUI 客户端、命令行、CPython、psutil、MLX-LM 0.32.2 及其 MLX 依赖。运行演示无需另装 Python、Xcode、模型或容器服务。

1. 下载 [LocalBench-arm64.dmg](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg) 和同一版本的 [SHA-256 校验文件](https://github.com/FLAMINGOFF/LocalBench/releases/latest/download/LocalBench-arm64.dmg.sha256)。在终端执行 `shasum -a 256 ~/Downloads/LocalBench-arm64.dmg`，逐一核对校验值的 64 个字符。如不一致，请停止安装。
2. 打开磁盘映像，将 **LocalBench.app** 拖入**应用程序**文件夹。推出磁盘映像，从“应用程序”打开 LocalBench。
3. 本版本采用临时签名，未经 Apple 公证。首次启动时，若 macOS 因无法验证开发者而阻止打开，只有在核对校验值且信任来源后，才可前往**系统设置 → 隐私与安全性 → 仍要打开**。校验值用于确认文件完整性，发布来源需单独核实。

### 评测实验室

选择**评测实验室 → 新建评测**，指定后端，添加一个或多个模型并选择套件。合成回放无需权重，可直接体验**对比结果**和**本地历史**。**社区榜单**支持本地导入，点击同步才读取 GitHub。分享前请阅读[实验室指南](../docs/lab.md#简体中文)。DMG 内置固定版本的 llama.cpp b13171，可直接选择本机 GGUF 文件。已有的 API 服务由你自行管理。

### 第一次对比

在**新建测试**页面点击**载入合成示例**，即可体验双模型对比。若需实测，用**本地目录**选择已有的 MLX-LM 模型权重，或安装 Ollama 后在**已发现**中选择本机已有的模型标签。加测 Python 题需要本机 Docker 和已安装、按摘要锁定的 Linux Python 镜像。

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
```

若以前手动指定过其他程序，可从侧栏菜单点击**恢复默认命令行**。从源码运行时，可点**选择命令行程序…**，按 ⇧⌘G 输入可信 `localbench` 程序的完整路径。通过 Finder 启动时不会自动继承终端中临时设置的环境变量。

| 数据 | 默认位置 |
| --- | --- |
| 客户端计划与生成的报告 | `~/Library/Application Support/LocalBench/` 下的 `Plans/` 和 `Reports/` |
| 客户端与命令行共用的历史记录 | `~/.localbench/history.sqlite3`，可用 `LOCALBENCH_HOME` 更改目录 |

计划和历史记录包含本地模型路径。客户端始终导出脱敏报告。若需留存回答，请在生成计划前主动开启原文留存。含原文的导出还需单独执行 `localbench report RUN_ID --include-raw`。配置选项和隔离限制见[命令行与模型指南](../README.md#简体中文)。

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
