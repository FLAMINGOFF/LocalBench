# LocalBench workspace · 工作区

[English](#english) · [简体中文](#简体中文) · [macOS](../macOS/README.md) · [Lab / 实验室](lab.md)

| Shortcut / 快捷键 | English | 简体中文 |
| --- | --- | --- |
| ⌘K | Command palette | 命令面板 |
| ⌘1 / ⌘2 / ⌘3 | Home, Lab setup, Lab history | 首页、新建评测、本地历史 |
| ⌘4 / ⌘5 | Checkup & chips, Test plan | AI 体检与芯片、测试计划 |
| ⌘O / ⌘, | Open a Lab JSON report, Settings & diagnostics | 打开实验室 JSON 报告、设置与诊断 |
| ⇧⌘P / ⌘. | Classic preflight, stop the active test | 经典预检、停止当前测试 |

## English

### Prepare a run

Use **Home → Try synthetic replay** without model weights, or **Scan once** to list installed models and local services. Save a configuration with **Save preset**. Return to **Home → Favorites & presets** to load, edit or remove it. Loading a preset leaves starting the run to you. Presets and favorites live in macOS preferences and can contain local paths and endpoints.

In **Benchmark Lab → New run**, click **Preview workload** to see the number of rows, rounds, cases and requests before loading weights. The request estimate includes warm-up and is a minimum for multi-step and sustained tests. Estimates of elapsed time require matching history. In **Test plan**, use **Run preflight** after each change to review capacity and missing measurements at each tier. Keep calibration and [AI checkups](checkup.md) supervised. A preview cannot guarantee [memory safety](capacity.md).

### Manage history

Use **History** to filter by model, backend or status and hide synthetic runs. **Compare runs** accepts 2–16 distinct runs with the same chip, physical memory and synthetic status, up to 1,024 result rows. Comparisons retain source IDs. Check the workload before interpreting a difference. Use [hardware insights](insights.md) for cross-chip comparisons.

**Archive** hides runs from the default view and preserves recovery data. Select **Archived → Restore** to bring them back. Check the selected count before deleting, including selections hidden by filters. Permanent deletion removes runs and checkpoints. Separate exports and public copies remain. For an interrupted run, **Resume unfinished run** preserves finished rows. Selected retries use zero-based indices from the original report.

### Terminal examples

Use the bundled CLI or skip the alias for a source install. Replace `RUN_A` and `RUN_B` with Lab IDs. The archive and restore commands change the local history view.

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench lab-preview --backend demo --model demo:a --suite math --language en
localbench lab-history --all --json
localbench lab-compare RUN_A RUN_B --json
localbench lab-manage archive RUN_A
localbench lab-manage restore RUN_A
localbench lab-show RUN_A --language en --out reports
localbench diagnostics --out diagnostics.json
```

### Diagnostics, updates and privacy

- **Settings & diagnostics** can change the CLI, export a local summary or locate macOS crash reports. The summary includes versions, memory readings and counts by run status and crash category. Raw crash reports are separate and may contain private data. Inspect files before sharing.
- **Check now** contacts GitHub for release metadata. Startup checks are optional. Downloads are user initiated and checked against the GitHub asset size and SHA-256. Ad hoc builds require manual replacement from the DMG. In-place replacement needs user confirmation, a writable destination, matching Developer ID team, bundle and version, and successful signature and Gatekeeper checks.
- `LOCALBENCH_HOME` defaults to `~/.localbench`. Classic, Lab and checkup histories use `history.sqlite3`, `lab.sqlite3` and `checkups.sqlite3`. Keep them private. Finder may not inherit Terminal settings. Live preview can expose response text on screen or in captured logs. Local services can forward input. [Community sharing](community.md) is voluntary. Opening the prepared issue link sends its fields to GitHub.

## 简体中文

### 准备评测

无需权重即可从**首页 → 体验合成回放**开始。**检测一次**可查找本机模型和服务。用**保存预设**记录配置，回到**首页 → 收藏与预设**载入、修改或移除。载入后需手动开始。预设和收藏保存在 macOS 偏好设置中，可能包含本机路径和服务地址。

在**评测实验室 → 新建评测**点**预览工作量**，加载权重前先看结果行数、轮数、题量与请求数。请求数包含预热，多步和持续测试还可能追加请求。估时需要匹配的历史记录。经典**测试计划**每次修改后都应重新**生成预检清单**，核对各档容量和缺失的实测依据。校准及 [AI 体检](checkup.md)需前台值守。工作量预览不能保证[内存安全](capacity.md)。

### 管理历史

在**本地历史**按模型、后端、状态筛选，或隐藏合成数据。**对比运行**可选 2 至 16 条同芯片、同物理内存的不同记录，总计最多 1,024 行。合成和实测需分开对比。对比保留原始运行编号，解读差异前请核对负载。跨芯片比较见[硬件库](insights.md)。

**归档**将记录从默认列表隐藏，保留恢复数据。可在**归档**视图选中记录并点**恢复**。删除前请核对已选条数，包括筛选后不可见的已选项。永久删除会同时移除记录及恢复数据，另存的报告和公开副本仍会保留。中断后可选**继续未完成的评测**保留完成行。按行重试采用原始报告中从零开始的行号。

### 终端示例

从源码安装时可跳过别名设置。将 `RUN_A` 和 `RUN_B` 换成实验室运行编号。归档与恢复命令会修改本机历史列表。

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench lab-preview --backend demo --model demo:a --suite math --language zh
localbench lab-history --all --json
localbench lab-compare RUN_A RUN_B --json
localbench lab-manage archive RUN_A
localbench lab-manage restore RUN_A
localbench lab-show RUN_A --language zh --out reports
localbench diagnostics --out diagnostics.json
```

### 诊断、更新与隐私

- **设置与诊断**支持更换命令行、导出本机诊断摘要和查找 macOS 崩溃报告。摘要含版本、内存读数、运行状态和崩溃类别统计。原始崩溃报告另存，可能包含个人信息。分享前请先检查文件。
- **立即检查**会访问 GitHub 查询发布信息，可选启动时自动检查。主动下载时校验 GitHub 资源大小和 SHA-256。临时签名版本需从 DMG 手动替换。应用内替换需用户确认，目标目录须可写，Developer ID 团队、应用标识和版本须匹配，还须通过签名及 Gatekeeper 检查。
- `LOCALBENCH_HOME` 默认指向 `~/.localbench`。经典测试、实验室和体检历史分别保存在 `history.sqlite3`、`lab.sqlite3` 和 `checkups.sqlite3`，请妥善保管。Finder 可能不继承终端设置。实时预览可能在屏幕和日志中显示回答原文。本机服务可能转发输入。[社区分享](community.md)完全自愿，打开预填议题链接就会把相应字段发送给 GitHub。
