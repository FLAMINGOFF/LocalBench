# Security · 安全

[Verify the package / 核验发行包](docs/distribution.md) · [Privacy / 隐私](PRIVACY.md)

## English

Use the latest stable release. Compare the DMG checksum with the SHA-256 in the release notes. The current ad hoc build lacks Apple notarization. Keep macOS security protections enabled.

For a sensitive report, use GitHub's **Report a vulnerability** option when available. If the option is absent, open a minimal issue requesting a private channel from [FLAMINGOFF](https://github.com/FLAMINGOFF). Omit sensitive details until a private channel is available. Include the affected version, expected behavior, impact and a minimal synthetic example in the private report. Never attach real keys, credentials, private prompts, model files or unredacted logs.

Use only trusted models, local endpoints, containers and media. A local API can forward requests. Code execution requires explicit configuration of the isolated judge. Review diagnostic summaries, exported reports, community submissions and patch exports before sharing. Ad hoc signatures, checksums and optional community signatures each have different trust properties. None establishes that an uploaded benchmark really ran on the stated hardware.

## 简体中文

请使用最新稳定版，并核对 DMG 与发布说明里的 SHA-256。当前版本使用临时签名，未经 Apple 公证。请保持 macOS 安全防护开启。

若 GitHub 提供 **Report a vulnerability**，请通过它私下报告安全问题。若没有该入口，可开一个简短的 Issue 向 [FLAMINGOFF](https://github.com/FLAMINGOFF) 索取私下联系方式，公开内容中请勿透露敏感细节。私下报告请提供受影响版本、预期行为、影响范围及最小合成示例。请勿提交密钥、凭证、私人提示词、模型文件或未脱敏日志。

请使用可信的模型、本地服务、容器和媒体。回环服务可能转发请求。代码执行判题需要显式配置隔离环境。分享前请复查诊断摘要、报告、社区投稿和补丁导出。临时签名、文件校验值和社区签名各有用途，都无法证明投稿者在指定硬件上实际完成了评测。
