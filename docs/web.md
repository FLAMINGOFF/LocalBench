# Apple Silicon leaderboard · 全球性能榜

[Open the board / 查看榜单](https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site/) · [English](#english) · [简体中文](#简体中文)

## English

The bilingual site presents a snapshot of open community issues. Use **Refresh from GitHub** to request the latest published snapshot. Page load, filtering, comparisons, language switching and downloads require no background connection. **Save offline page** makes a standalone HTML file with the current data. The page does not read your local Lab history.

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

### Database, sharing and API v2

The hardware directory groups actual submissions by chip and RAM. The model directory groups them by model label, weight digest and quantization. A separate `LocalBench` field lists observed app versions. Model revisions and licenses remain empty unless maintainers match the exact digest to a public source. The registry’s `models` array accepts `digest`, `version`, `license` and `issue`. Use an SPDX license identifier or a documented short license name and link the evidence issue to the original model card or license. Never infer a license from a model name. The directory contains no simulated machines or projected speeds.

Select a matched group to compare two individual results and view medians for all participating chip and memory combinations. Check how many submissions contributed to each median. **Share result** opens the browser’s share sheet or copies a summary. **Copy README badge** creates Markdown linking a public score to a generated SVG badge. The badge shows its reported generation speed or an unranked label. A verified public key links to a profile listing all its visible signed results. See the [independent review and withdrawal rules](community.md#independent-review-appeal-and-withdrawal).

The [API v2 index](https://raw.githubusercontent.com/FLAMINGOFF/LocalBench/board-data/api/v2/index.json) is the discovery point. Resolve its resources relative to `api/v2/`. The original v1 snapshot remains available. Static servers and raw GitHub files do not process query filters.

| Static resource | Meaning |
| --- | --- |
| `pages/1.json` | Scores in pages of 50 with `previous` and `next` relative to the current page |
| `filters.json` | Field values mapped to files of matching score IDs. Intersect lists for combined filters |
| `scores/{id}.json` · `badges/{id}.svg` | Result with decision chain, public link and README badge |
| `profiles/{fingerprint}.json` | Verified signing key and linked score IDs |
| `hardware.json` · `models.json` · `comparisons.json` | Observed devices, documented models and matched device medians |
| `reviews.json` · `stats.json` | Accepted public decisions and summary counts |

To query a snapshot over HTTP, point the local service at a generated directory or a checkout of the `board-data` branch. It binds to `127.0.0.1` and serves read-only JSON and SVG. Restart it after changing the snapshot. Port `0` chooses an available port.

```sh
localbench board-serve --root /tmp/board --port 8787
curl 'http://127.0.0.1:8787/api/v2/scores?backend=mlx&ranked=yes&page=1&per_page=20'
```

The dynamic route accepts exact values for `model`, `chip`, `memory_gib`, `backend`, `version`, `quantization`, `cohort`, `review`, `profile` and `ranked=yes|no`. Page numbers start at one. Page size ranges from 1 to 100. Unknown fields, duplicate parameters and invalid pages return HTTP 400. GET and HEAD support ETags. The service reads the requested snapshot at startup. It never syncs, uploads or serves arbitrary files.

For repeated public builds, supply a dedicated cache outside the output directory. Use `--full` after issue transfers or deletions. The workflow also reconciles nightly. Publish the complete API tree so superseded score pages and badges are removed. The offline page’s manual refresh uses a single HTTPS GET with a 64 MiB size limit and 65,536-entry limit. Larger collections remain available through paginated resources.

```sh
python3 scripts/build_site.py --out /tmp/board --sync --cache /tmp/board-index
```

## 简体中文

双语网页提供开放的 GitHub 社区议题快照。点击**从 GitHub 刷新**才会请求最新发布的数据。筛选、切换语言、比较和下载都可以离线完成。**保存离线网页**会将当前数据与页面打包为一个 HTML 文件。网页不读取本机实验室历史。

网站只展示能识别 Apple 芯片与内存的 v3 性能记录，支持 MLX、受管 Ollama 和本地 GGUF。没有真实提交时保留空榜。按模型、芯片、后端、内存或 LocalBench 版本筛选时保留原组内排名。点击模型可查看证据，点击组别可聚焦同负载记录，签名者页面按已验证的公钥归集。离线文件复制的链接为片段，需附在榜单地址之后。

### 提交与复核

1. 在 Mac 上使用真实模型完成一次无错误的性能测试。按[社区导出说明](community.md#简体中文)或在结果页面分享。打开预填链接前先检查 JSON。打开链接即将数据传给 GitHub，提交议题后数据与账号均公开。
2. 每次构建会核对议题标题、正文、数据结构、内容摘要、可选签名和工作负载证据，重新计算标记与排名。证据不足或有异常标记的记录可能无法排名。关闭议题可从后续构建中移除，已有副本可能保留。
3. 有疑问时，从成绩详情进入原议题，核对参数并独立复测。反馈请附脱敏证据。榜单不展示 GitHub 用户名、提示词、本地路径与设备序列号。同一公钥的签名记录可以关联，签名无法证明设备真实性或测试公平性。

**对比与趋势**只比较同组已排名的记录，变化率以 A 为基准。能耗只在功耗来源一致时比较。历史曲线按同组同芯片同内存的 GitHub 发布时间排列，可能来自不同用户，不能据此判断某一台设备的老化或跨版本性能变化。统计采用组内各条成绩的中位数。

### 数据接口与本地构建

上方表格的三个只读 GET 资源分别提供完整快照、统计数据和签名者索引。成绩、签名者和比较组的地址片段分别是 `#result=<64 位十六进制 ID>`、`#profile=<64 位公钥摘要>`、`#cohort=<16 位分组 ID>`。点击刷新时，从仓库 `board-data` 分支读取完整公开快照，不发送凭据。失败会保留现有数据。若托管方限制跨域访问，可直接下载 JSON 或使用命令行同步。

在源码目录安装 Python 3.11+ 和 `cryptography>=42` 后，按英文部分的命令构建。默认离线生成空榜。`--source` 仅供本地预览。公开部署请使用 `--sync`，它与命令行共用受限的 GitHub 导入器。输出目录包含 `index.html` 和 `api/v1/*.json`，支持子目录部署。可选浏览器测试需要 Python Playwright 和本机 Chromium，测试会在本地拦截刷新请求。

### 资料库、分享与 API v2

设备库按芯片与内存归集实测。模型库按名称、权重摘要与量化方式归集。LocalBench 版本独立列出。模型版本与许可只有在维护者核对具体摘要和公开证据后才显示。登记表 `models` 数组包含 `digest`、`version`、`license`、`issue`。请使用 SPDX 标识或有据可查的简短许可名，在证据议题中链接原始模型卡或许可证。不要从名称推定许可。资料库不填入模拟设备或预测速度。

选择同一比较组后，可对比两条成绩并查看各芯片和内存组合的中位数，注意实际样本数。**分享成绩**会打开系统分享面板或复制摘要。**复制 README 徽章**会生成指向公开成绩的 Markdown。SVG 徽章显示自报速度或未排名标记。可通过已验证公钥查看签名者的公开记录。复核、申诉和撤回流程见[社区说明](community.md#独立复核申诉与撤回)。

从 [API v2 索引](https://raw.githubusercontent.com/FLAMINGOFF/LocalBench/board-data/api/v2/index.json) 出发，在 `api/v2/` 下读取资源。`pages/1.json` 起每页 50 条，前后页链接相对于当前页。`filters.json` 指向按字段值分组的成绩 ID 文件，组合筛选可取交集。`scores/{id}.json` 为成绩详情，`badges/{id}.svg` 为徽章，`profiles/{fingerprint}.json` 为签名者记录。设备、模型、多设备比较、复核和统计资源依次是 `hardware.json`、`models.json`、`comparisons.json`、`reviews.json` 和 `stats.json`。v1 快照继续保留。静态文件不处理查询参数。

按英文部分示例将 `localbench board-serve` 指向生成目录或 `board-data` 分支检出目录。本地服务仅监听 `127.0.0.1`，仅支持读取指定的 JSON 和 SVG。端口 `0` 表示自动选择。更改快照后需重启。服务不会同步、上传或开放任意本机文件。

`/api/v2/scores` 支持按模型、芯片、内存、后端、应用版本、量化、比较组、审核状态、公钥指纹和排名状态精确筛选，具体字段见英文部分。页号从 1 开始，每页 1 至 100 条。未知字段、重复参数、无效页码会返回 HTTP 400。GET 和 HEAD 支持 ETag。

反复构建时用 `--cache` 指定输出目录外的专用缓存，删除或转移议题后用 `--full` 完整核对。公开工作流也会每天核对。发布完整 API 目录，确保旧页面和徽章一并移除。离线网页手动刷新时只读取一次 HTTPS 快照，限制为 64 MiB 和 65,536 条。更大集合可使用分页接口。
