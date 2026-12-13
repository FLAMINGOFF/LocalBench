# Changelog · 更新记录

## [0.5.0](https://github.com/FLAMINGOFF/LocalBench/releases/tag/v0.5.0) · 2026-12-13

### English

- Start a [Mac AI checkup](docs/checkup.md) with installed weights. The overall grade needs evidence for all six dimensions. Review context tiers, matching history and the estimated cost of an upgrade.
- Preview work, search with **⌘K**, track cases and expected completion, retry rows and compare or archive runs. The Mac interface adds Japanese and Korean. Some technical messages and reports use English.
- The Lab now offers 32 suites including prefill, decode, mixed load and resident model tests. Review first-text percentiles, phase energy, KV use and memory trends where supported.
- Run 2,592 cases across 21 banks. Import licensed records in 32 external formats or custom JSONL. Prepare local PDF pages, video frames and WAV transcription tasks. Export SWE-bench predictions for separate evaluation.
- Review v3 scores on the [public board](https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site). Compare matched workloads, check optional Ed25519 signatures and inspect anomaly flags. Legacy or insufficiently identified entries stay unranked.
- Fixed startup results for truncated input, mixed model comparisons and missing local history for private model names. Added release integrity checks, a dedicated Homebrew tap, bilingual guides and redacted diagnostics.

### 简体中文

- 使用已安装的模型做 [Mac AI 体检](docs/checkup.md)。六项证据齐备后给出总分，支持上下文逐档检测、同条件历史回归与升级成本估算。
- 支持任务量预览、⌘K 快捷搜索、逐题进度、预计完成时间、按行重试、批量归档与历史对比。Mac 界面增加日语和韩语，部分技术提示和报告使用英语。
- 实验室增至 32 类评测，包含预填充、解码、混合负载和多模型驻留测试。在设备及后端支持时显示首字延迟分位数、分阶段能耗、KV 占用和内存趋势。
- 内置 21 个题库共 2,592 题。支持 32 种外部格式及自定义 JSONL，需自行准备有权使用的数据。可制作 PDF 单页、视频抽帧和 WAV 听写任务，并导出 SWE-bench 预测供独立评测。
- [公开榜单](https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site)提供 v3 同条件排名、可选 Ed25519 签名与异常标记。旧版记录或身份信息不足的成绩只展示，不参与排名。
- 修复启动测试输入截断后判为成功、不同模型混排及私有模型名称丢失本地历史等问题。新增发布校验、项目自有 Homebrew 仓库、双语指南和脱敏诊断。

## [0.4.0](https://github.com/FLAMINGOFF/LocalBench/releases/tag/v0.4.0)

Hardware telemetry, context and concurrency sweeps, hardware records, local recommendations and report exports. 设备监测、上下文与并发扫描、硬件记录、模型推荐和报告导出。

## [0.3.0](https://github.com/FLAMINGOFF/LocalBench/releases/tag/v0.3.0)

Benchmark Lab, batch runs, custom datasets and local inference services. 评测实验室、批量测试、自定义题库与本地推理服务。

## [0.2.1](https://github.com/FLAMINGOFF/LocalBench/releases/tag/v0.2.1)

SwiftUI app and self-contained CLI for Apple Silicon. 内含 SwiftUI 客户端和独立 CLI 的 Apple Silicon 安装包。
