# Verify a release · 验证发行包

[Releases](https://github.com/FLAMINGOFF/LocalBench/releases) · [Security / 安全](../SECURITY.md) · [Backups / 备份](transfer.md)

## English

Download `LocalBench-arm64.dmg` and its matching `.sha256` from the same release. In that directory, verify the checksum. A recent GitHub CLI can also check the artifact attestation against this repository and its build workflow.

```sh
shasum -a 256 -c LocalBench-arm64.dmg.sha256
gh attestation verify LocalBench-arm64.dmg --repo FLAMINGOFF/LocalBench \
  --signer-workflow FLAMINGOFF/LocalBench/.github/workflows/dmg.yml
```

Stop if verification fails. From v0.6.0, each release also provides these companions.

| File suffix | Contents |
| --- | --- |
| `.cdx.json` | CycloneDX 1.5 listing bundled CPython, llama.cpp and installed Python wheels, with input archive digests |
| `.licenses.txt` | Distribution notices, declared licenses and collected license texts. See also metadata inside the app. |
| `.build.json` | Source commit, workflow run, toolchain versions, runtime lock digest and the sizes and hashes of the image, inventory and notices |

The workflow checks the artifact archive, release tag, receipt and DMG attestation before attaching files. To verify the provenance of a companion, run the same `gh attestation verify` command with that file. The inventory covers packaged distributions. System frameworks, individual nested native libraries, external models, datasets and user-provided services are outside that inventory.

The v0.7.0 build uses an ad hoc macOS signature and lacks Apple notarization. GitHub provenance identifies its build workflow. Verify before installing and keep macOS protections enabled. Updates and earlier versions require manual installation from a checked disk image for this build. Back up your history first. Older versions may be unable to read newer databases. Keep the newer data directory intact.

## 简体中文

从同一版下载 `LocalBench-arm64.dmg` 和 `.sha256`，在下载目录执行上方命令。第一条核验文件完整性，第二条用较新版 GitHub CLI 核验来源仓库和构建工作流。校验失败请停止安装。

v0.6.0 另提供 `.cdx.json` 组件清单、`.licenses.txt` 第三方许可与声明，以及 `.build.json` 构建记录。记录包含源码提交、构建编号、工具链、依赖锁摘要和三个文件的大小与摘要。可将第二条命令的文件名替换为任一附件以核验来源。清单覆盖 CPython、llama.cpp 和实际安装的 Python 发行包，未逐一清点系统框架和嵌套的原生库。用户自备的模型、数据与服务也不在其中。

本版使用 macOS 临时签名，未经 Apple 公证。GitHub 构建证明用于确认构建来源。请保持系统防护开启。更新或回退时需手动从已核验的 DMG 安装。请先备份并保留新版数据目录，旧版可能无法识别新数据库。

## Release channels · 更新渠道

An ad hoc build checks GitHub versions and validates the selected disk image before manual installation. For a Developer ID distribution the maintainers can enable Sparkle 2.10.1 with `LB_SPARKLE_PUBLIC_KEY` as an Actions variable, the matching `LB_SPARKLE_PRIVATE_KEY` in repository secrets and the Apple signing credentials described in [the build script](../macOS/Packaging/release-signing.sh). Keep a stable key pair across releases. The private key stays out of the source, DMG, arguments and feed. An invalid pair prevents publishing. The optional feed at `releases/latest/download/LocalBench-arm64.dmg.appcast.xml` contains a signed enclosure. Periodic checking starts disabled. The compatibility job uses a disposable signing identity and checks rejection of a changed artifact. It does not establish Apple approval or sign a release.

临时签名版本通过 GitHub 查询更新，校验通过后手动安装。正式 Developer ID 发行版可提供 Actions 变量 `LB_SPARKLE_PUBLIC_KEY`、配套私钥机密 `LB_SPARKLE_PRIVATE_KEY` 和 Apple 签名凭据，启用 Sparkle 签名更新。密钥需要跨版本保持稳定。构建时会先验证安装包签名，再生成可选的更新源。定期检查默认关闭。兼容性任务仅用一次性密钥测试签名与篡改拒绝。它不提供 Apple 公证。

## Platform coverage · 平台覆盖

The shipping image targets macOS 15 and newer on Apple Silicon. CI builds and tests the client on macOS 15 and checks the WidgetKit extension and Sparkle build on macOS 26. An Intel cross-compile verifies the Swift client architecture only. The bundled MLX Metal runtime, reference hardware tests and disk image are arm64-specific. WidgetKit displays periodic OS memory snapshots and needs no shared browsing history or model data. Widget availability depends on system registration and signing policy. The live floating monitor runs independently of WidgetKit.

安装包仅面向 macOS 15 及以上的 Apple Silicon 设备。自动化检查覆盖 macOS 15 客户端测试以及 macOS 26 桌面组件和签名更新构建。Intel 只验证了 Swift 客户端的交叉编译。内置 MLX Metal 运行时、硬件基准和 DMG 均针对 arm64。桌面组件显示周期性内存快照，可用性取决于系统注册及签名策略。客户端实时悬浮窗无需 WidgetKit。
