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

The v0.6.0 build uses an ad hoc macOS signature and lacks Apple notarization. GitHub provenance identifies its build workflow. Verify before installing and keep macOS protections enabled. Updates and earlier versions require manual installation from a checked disk image for this build. Back up your history first. Older versions may be unable to read newer databases. Keep the newer data directory intact.

## 简体中文

从同一版下载 `LocalBench-arm64.dmg` 和 `.sha256`，在下载目录执行上方命令。第一条核验文件完整性，第二条用较新版 GitHub CLI 核验来源仓库和构建工作流。校验失败请停止安装。

v0.6.0 另提供 `.cdx.json` 组件清单、`.licenses.txt` 第三方许可与声明，以及 `.build.json` 构建记录。记录包含源码提交、构建编号、工具链、依赖锁摘要和三个文件的大小与摘要。可将第二条命令的文件名替换为任一附件以核验来源。清单覆盖 CPython、llama.cpp 和实际安装的 Python 发行包，未逐一清点系统框架和嵌套的原生库。用户自备的模型、数据与服务也不在其中。

本版使用 macOS 临时签名，未经 Apple 公证。GitHub 构建证明用于确认构建来源。请保持系统防护开启。更新或回退时需手动从已核验的 DMG 安装。请先备份并保留新版数据目录，旧版可能无法识别新数据库。
