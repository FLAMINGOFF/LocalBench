# Apple Silicon leaderboard · 全球性能榜

[Open the board / 查看榜单](https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site/) · [English](#english) · [简体中文](#简体中文)

## English

The bilingual site presents a snapshot of recent open community issues. Use **Refresh from GitHub** to request the latest published snapshot. Page load, filtering, comparisons, language switching and downloads require no background connection. **Save offline page** makes a standalone HTML file with the current data. The page does not read your local Lab history.

The site covers v3 performance submissions for identified Apple Silicon hardware running MLX, managed Ollama or local GGUF. Empty snapshots show no example scores. Filtering by model, chip, backend, memory or LocalBench version preserves each result’s original rank within its matched group. Select a model to see its evidence, a group to isolate comparable records or a verified signing key to see that key’s profile. Links in a local file are fragments to append to a copy of the board.

### Submit and review

1. Finish a real performance run with no errors. Follow the [community export guide](community.md#english), or use the sharing action in Results. Review the exported JSON before opening a prefilled GitHub link. Opening sends data to GitHub. Submitting the issue makes the entry and account public.
2. A public refresh validates issue titles, bodies, schemas, digests, signatures when present, and workload evidence. It recomputes flags and ranks. Missing evidence and flags can prevent ranking. Closing the issue removes it from future builds. Existing copies may persist.
3. For a disputed record, use its issue link, compare the reported parameters and evidence with an independent run and comment with redacted findings. The board does not expose GitHub usernames, prompts, local paths or device serials. Signed records with the same key are linkable. A signature alone cannot certify the test or hardware.

**Compare & track** uses only ranked observations from one matching group. Changes are relative to A. Energy comparison also requires matching power sources. Speed history follows issue publication order for a given chip and memory size. Different people may contribute to one series. It does not measure a single device’s aging or changes across workload versions. Statistics use per-group medians across entries.

### Static API and local build

| Resource | Contents |
| --- | --- |
| [api/v1/scores.json](https://raw.githubusercontent.com/FLAMINGOFF/LocalBench/board-data/api/v1/scores.json) | Full snapshot with `api_version`, UTC `generated`, `source`, `entries`, `stats` and `profiles` |
| [api/v1/stats.json](https://raw.githubusercontent.com/FLAMINGOFF/LocalBench/board-data/api/v1/stats.json) | Counts and medians for ranked groups |
| [api/v1/profiles.json](https://raw.githubusercontent.com/FLAMINGOFF/LocalBench/board-data/api/v1/profiles.json) | SHA-256 fingerprints of verified Ed25519 public keys mapped to result IDs |

Public links use `#result=<64 hex digits>`, `#profile=<64 hex digits>` or `#cohort=<16 hex digits>`. Append a fragment to the board URL. All endpoints are static GET resources. Only the explicit refresh reads the full snapshot from the repository’s `board-data` branch. No credentials are sent. A failed refresh retains the current snapshot. If a host blocks cross-origin requests, download the published JSON or use the CLI sync instead.

From a source checkout with Python 3.11+ and `cryptography>=42` installed, choose one command.

```sh
python3 scripts/build_site.py --out /tmp/board
python3 scripts/build_site.py --out /tmp/board --source entry.json
python3 scripts/build_site.py --out /tmp/board --sync
```

The first command builds an empty offline board. The second uses an explicit local file for private preview only. The third reads public GitHub issues using the same bounded importer as the CLI. Deploy only the third build. The output contains `index.html` and `api/v1/*.json` and works under a subdirectory. The browser tests intercept refresh requests locally.

```sh
python3 -m unittest tests.test_site
LOCALBENCH_CHROMIUM=/usr/bin/chromium python3 -m unittest tests.test_site
```

The optional second test requires Python Playwright and the path to an installed Chromium executable.

## 简体中文

双语网页提供近期开放的 GitHub 社区议题快照。点击**从 GitHub 刷新**才会请求最新发布的数据。筛选、切换语言、比较和下载都可以离线完成。**保存离线网页**会将当前数据与页面打包为一个 HTML 文件。网页不读取本机实验室历史。

网站只展示能识别 Apple 芯片与内存的 v3 性能记录，支持 MLX、受管 Ollama 和本地 GGUF。没有真实提交时保留空榜。按模型、芯片、后端、内存或 LocalBench 版本筛选时保留原组内排名。点击模型可查看证据，点击组别可聚焦同负载记录，签名者页面按已验证的公钥归集。离线文件复制的链接为片段，需附在榜单地址之后。

### 提交与复核

1. 在 Mac 上使用真实模型完成一次无错误的性能测试。按[社区导出说明](community.md#简体中文)或在结果页面分享。打开预填链接前先检查 JSON。打开链接即将数据传给 GitHub，提交议题后数据与账号均公开。
2. 每次构建会核对议题标题、正文、数据结构、内容摘要、可选签名和工作负载证据，重新计算标记与排名。证据不足或有异常标记的记录可能无法排名。关闭议题可从后续构建中移除，已有副本可能保留。
3. 有疑问时，从成绩详情进入原议题，核对参数并独立复测。反馈请附脱敏证据。榜单不展示 GitHub 用户名、提示词、本地路径与设备序列号。同一公钥的签名记录可以关联，签名无法证明设备真实性或测试公平性。

**对比与趋势**只比较同组已排名的记录，变化率以 A 为基准。能耗只在功耗来源一致时比较。历史曲线按同组同芯片同内存的 GitHub 发布时间排列，可能来自不同用户，不能据此判断某一台设备的老化或跨版本性能变化。统计采用组内各条成绩的中位数。

### 数据接口与本地构建

上方表格的三个只读 GET 资源分别提供完整快照、统计数据和签名者索引。成绩、签名者和比较组的地址片段分别是 `#result=<64 位十六进制 ID>`、`#profile=<64 位公钥摘要>`、`#cohort=<16 位分组 ID>`。点击刷新时，从仓库 `board-data` 分支读取完整公开快照，不发送凭据。失败会保留现有数据。若托管方限制跨域访问，可直接下载 JSON 或使用命令行同步。

在源码目录安装 Python 3.11+ 和 `cryptography>=42` 后，按英文部分的命令构建。默认离线生成空榜。`--source` 仅供本地预览。公开部署请使用 `--sync`，它与命令行共用受限的 GitHub 导入器。输出目录包含 `index.html` 和 `api/v1/*.json`，支持子目录部署。可选浏览器测试需要 Python Playwright 和本机 Chromium，测试会在本地拦截刷新请求。
