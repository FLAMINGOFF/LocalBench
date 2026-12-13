# Community leaderboard · 社区性能榜

[English](#english) · [简体中文](#简体中文)

## English

Community entries are **self-reported**. The board stores them separately from local measurements. A fast entry says nothing about accuracy, stability or whether a model fits your Mac. The content hash catches edits and duplicate imports. Anyone can recalculate it, so it cannot establish authenticity.

### Share one result

1. Finish a real Lab run with the performance suite. Replace `RUN_ID` with its ID and `0` with the row number in the complete report, counting from zero. The run and row must be complete with no row errors. Every repetition must have a valid time to first text, total time and generation speed. Demo runs, KV sweeps and speculative decoding experiments are excluded.
2. Generate the small file locally and review its contents.

```sh
localbench community export RUN_ID --row 0 --out entry.json --json
cat entry.json
```

3. For offline exchange, share only `entry.json` with the intended recipient. For public submission, use the [browser preview](https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site/#submit) or open the returned `url`. **Opening the draft transmits the entry to GitHub** and may put it in browser history. Check the title and body, then submit the issue yourself. GitHub publicly associates the issue with your account and any public profile information.

The entry contains a restricted model label, backend, LocalBench version, chip family, rounded memory in GiB, workload settings including the seed, mean timings and rates, and public content hashes. Unrecognized model labels become `other`. API-only runs use `Unknown` and zero for unverified server hardware. The entry omits paths, private model labels, account names, device IDs, run IDs, endpoints, private keys, prompts and replies. Review the combination of fields for identifying details before sharing. The CLI wrapper includes your local destination path. Share the file itself.

### Optional one-step submission

Each result gets a pseudonym `Mac-` followed by the first ten characters of its ID. That label hides your account from the rendered table. Anyone can follow an issue link to the public author. A signing key and rare hardware configuration may link records.

After inspecting the file, you may publish immediately with a dedicated GitHub token that can create issues on this repository. Supply it as `LOCALBENCH_SUBMISSION_TOKEN` through a private environment or secret manager. Never put it in an argument or the exported JSON. The acknowledgment authorizes one public post. The CLI ignores general GitHub credentials and the read-only sync token. If the response is lost, check GitHub before trying again.

```sh
localbench community submit entry.json --acknowledge-public-account --json
```

To avoid publishing from your own account, a trusted organization can run the optional review inbox. **No public relay is configured.** Replace the example host only after checking the operator and retention policy. A relay sees your IP address and public score data. No GitHub token, account or cookies are forwarded. The acknowledgment permits a reviewer to publish later using a designated account. A `queued` response is a receipt, `duplicate` means the same ID is already queued. Neither guarantees publication.

```sh
localbench community submit entry.json --relay https://review.example.org/v1/submissions --acknowledge-public-account --json
```

Operators can start a loopback inbox from a source installation. Use a separate non-publishing account and a private directory. Expose only HTTPS POST to `/v1/submissions` through a trusted reverse proxy with access control, request and rate limits, and minimal logging. Do not serve the queue directory. The default inbox accepts 500 files up to 4 KiB each. It rejects duplicate IDs, credentials, unexpected fields and invalid scores. It stores only validated JSON. Review files locally, publish selected entries separately with the direct command above, then remove handled files under your published retention policy. Provide a private contact for corrections and withdrawal by result ID.

```sh
python3 -m localbench.community_relay --root "$HOME/.localbench-inbox" --port 8788 --capacity 500
```

### Browse or combine results

```sh
localbench community list --import entry.json
localbench community list --json > shared-board.json
localbench community list --import shared-board.json
localbench community list --sync
```

Listing and importing work offline. You can also import a JSON array of entries. The importer validates each entry, recomputes ranks, ignores supplied origin labels and counts rejected records. Invalid JSON or an oversized file stops the import. Keep each input and the offline import cache below 4 MiB. The public database is separate.

The list command contacts GitHub only with `--sync`. It reads issues from `api.github.com/repos/FLAMINGOFF/LocalBench/issues` in pages of 50, following changes in ascending update order through the last page. Requests are anonymous by default. You can set `LOCALBENCH_COMMUNITY_TOKEN` for read-only access if GitHub rate limits a shared IP. Credentials go only to this HTTPS host. The client rejects redirects, responses over 4 MiB and repeated pages. Each connection times out after six seconds.

A first refresh indexes the repository. Later refreshes overlap the previous update cursor by one minute, include closures and replace edited records by issue number. A removed or transferred issue can disappear from GitHub’s change feed. The next refresh after 24 hours performs a full reconciliation. The public workflow also requests full scans on deletion and transfer. An interrupted fetch leaves the last complete index intact. No local score is uploaded.

### Independent review, appeal and withdrawal

Only still-ranked entries with an authorized independent `reproduced` decision as their latest review receive the official review badge. A trusted submission key alone is insufficient. Exact result IDs collapse into one entry. When different IDs reuse the same per-round timing evidence in the same chip, RAM and cohort, the earliest eligible public issue keeps its position. Later copies receive `duplicate_evidence` and remain unranked.

- **Review**. Open the result’s source issue. Reproduce the workload separately and open a new evidence issue with the score ID, settings, matching group, observed lengths and redacted measurements. Do not post prompts, raw reports or private keys. A reviewer can document a replication (`reproduced`) or a discrepancy (`disputed`). A dispute suspends public ranking.
- **Appeal**. Link a new issue to the challenged decision and attach independent evidence. A maintainer records `appealed`. A different reviewer from the original dispute or prior upheld decisions must sign the outcome. `upheld` keeps the suspension and `reinstated` removes that administrative suspension. Automatic flags and missing evidence still prevent ranking. The public result page links each accepted decision to the evidence issue. Local CLI ranks do not consume the website’s editorial registry.
- **Withdraw**. Close the submission issue to remove it on the next successful refresh. If you no longer control the issue, ask maintainers for a signed `withdrawn` decision. It removes the record from later site builds. Existing downloads, caches and Git history can survive withdrawal. Corrections can use a new submission after closing the old one.

The public build reads `scripts/site/registry.json` from the repository’s main branch. Reviewer key fingerprints must be separately authorized in `LOCALBENCH_REVIEWERS` as a comma-separated list. The default list is empty. A reviewer must be independent of the submitter and disclose conflicts. Validation rejects a matching signing key, but distinct keys alone cannot prove distinct people. Maintainers must check the actual public evidence and reviewer independence before merging a proposal.

From a source checkout, create a proposal locally with the following command. Replace `SCORE_ID` and `123` with the full score digest and the separate evidence issue. Add `--previous DECISION_ID` after the first decision. Submit the resulting public JSON object for review as an addition to the registry’s `reviews` array. Never commit the PEM file.

```sh
python3 -m localbench.community_review SCORE_ID disputed --issue 123 --sign-key /path/to/reviewer.pem
```

Each signed decision covers the target ID, action, evidence issue and previous decision digest. A broken chain, unrecognized key or invalid signature stops publication. Reviewer keys are separate from `LOCALBENCH_TRUSTED_KEYS`, which marks recognized score signers only.

### Sign and verify a submission

Signing is optional. In the app, choose a private Ed25519 PEM before saving. From Terminal, use an existing key or create a dedicated unencrypted one in a new private directory with OpenSSL 3. Keep it off shared disks. Anyone with that file can sign as you.

```sh
umask 077
mkdir "$HOME/.localbench-signing" && openssl genpkey -algorithm Ed25519 -out "$HOME/.localbench-signing/key.pem"
localbench community export RUN_ID --row 0 --sign-key "$HOME/.localbench-signing/key.pem" --out signed.json
localbench community list --import signed.json --json
```

The private key stays local. Sharing exposes the public key and can link multiple submissions. To find the signer's fingerprint in a received file, use the following command. Check the fingerprint independently with the signer before pinning it. Never trust a key solely because it accompanied a result.

```sh
python3 -c 'import base64,hashlib,json; print(hashlib.sha256(base64.b64decode(json.load(open("signed.json"))["signature"]["key"])).hexdigest())'
LOCALBENCH_TRUSTED_KEYS='REPLACE_WITH_VERIFIED_FINGERPRINT' localbench community list --json
```

The ID is SHA-256 of the canonical entry excluding `id` and `signature`, with sorted keys and compact JSON. The signature covers `LocalBench community v3`, a zero byte and the 32-byte ID. Public keys and signatures use standard Base64. Signed and unsigned copies of identical measurements share an ID. The CLI rechecks signatures on every read and ignores untrusted review labels. Invalid signatures are rejected. Without `cryptography>=42`, signed rows stay unranked.

`review` reports `unsigned`, `signed` (valid signature from an unpinned signer), `trusted` (key fingerprint explicitly pinned in `LOCALBENCH_TRUSTED_KEYS`, comma-separated), `legacy`, `unavailable` or `flagged`. No signing keys are trusted by default. Signing authenticates the submitted bytes. Independent review of the recorded evidence is still required to establish measurement quality. See [reviewed bundles](insights.md#add-an-offline-reviewed-bundle).

### How ranks work in v3

Version 3 adds model and engine fingerprints. These include the available weight digest, manifest, tokenizer and template, engine version or executable digest, sampling and batch settings. Matching names alone cannot enter a ranked cohort. A separate digest covers per-round generation speed, total time and time to first text. The exporter checks those means against the report. Full-coverage energy readings can include joules per token and a power-source hash. Hashes can reveal that two entries use the same model or configuration.


The v2 fields include sample count, reported quantization, timing source, mean observed input and output lengths, and two digests. The first digest covers prompt fingerprints in execution order. The second covers each repetition's actual input length, generated length and cache hits, retaining unknown values separately from zero. Missing throughput in any repetition omits the optional throughput mean.

Ranked rows match on workload, length and configuration fingerprints, quantization, timing source, actual token counts and sample size, plus LocalBench version, model label, backend, context, requested input and output lengths, repetitions, warm-ups, concurrency setting and seed. Per-row settings take precedence in a sweep. Higher mean generation tokens per second ranks first. Equal rates share a rank. A rank of one for a single entry provides no comparative evidence.

Older v1 and v2 files, cached entries and GitHub issues remain readable without ranks. Only managed runs on identified Apple M-series hardware with known RAM, model, runtime and quantization can rank. Estimated, mixed or unknown speed sources, missing length evidence, unknown model labels and missing prompt fingerprints also yield no rank. Reported native speeds and server-provided speeds are separate. Matching public labels cannot guarantee identical weights or tokenizers. See [hardware insights](insights.md) for local history and reviewed evidence.

Check `flags` before comparing. Results above 100,000 tokens/s or below 0.1 ms total time trigger `extreme_rate`. For 16 or more generated tokens, a rate × total time below 10% of the tokens after the first triggers `timing_mismatch`. With at least five eligible rows on matching chip, memory and cohort, results outside one fifth to five times the median trigger `cohort_outlier`. These rules flag entries for human review, omit them from ranks and leave them visible. Recheck the run, compare raw numeric evidence privately, then close or replace an erroneous public issue. The board records the GitHub creation time only for synced issues.

Under `LOCALBENCH_HOME` (default `~/.localbench`), offline imports use `community-v1.json`. Public results and refresh counts use `community-public.sqlite3`. Removing both while the app is closed clears these caches without changing Lab history.

Performance requests run one at a time even when the same session includes a stress test. The board records concurrency as 1, except for a managed GGUF server, which reserves its configured number of slots for the whole session.

## 简体中文

社区成绩由用户自行报告，未经独立核验，单独保存在社区缓存中。生成速度不能说明准确率、稳定性或你的 Mac 能否装下模型。内容摘要可以发现意外修改和重复导入，任何人都能重算摘要，不能用它证明结果真实。

### 分享一条成绩

1. 在实验室用真实模型完成性能测试。将下面的 `RUN_ID` 换成运行编号，`0` 换成完整报告中从零开始的行号。整次运行和所选行都要完成，该行须无错误，且每轮都有有效的首段正文等待、总耗时和生成速度。合成示例、KV 扫描和推测解码实验不能提交。
2. 在本机生成文件并检查内容。

```sh
localbench community export RUN_ID --row 0 --out entry.json --json
cat entry.json
```

3. 离线交流时只分享 `entry.json`。公开提交时可以先在[网页本地预览](https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site/#submit)，也可打开返回的 `url`。**打开草稿即会把成绩传给 GitHub**，浏览器也可能保留链接。核对预填的标题和正文，再自行提交 Issue。GitHub 会公开显示提交账号及个人主页的公开信息。

文件包含受限的模型标签、后端、LocalBench 版本、芯片系列、取整后的 GiB 内存容量、含种子的测试设置、耗时和速度均值及公开字段的摘要。无法识别的模型标签显示为 `other`。仅通过 API 运行时，服务器硬件未核实，芯片显示 `Unknown`，内存记为零。文件不含路径、私有模型名、账号、设备标识、运行编号、服务地址、私钥、提示词或回答。分享前仍需确认字段组合是否可识别个人。命令行返回值含本机保存路径，请直接分享文件。

### 可选的一步发布与代投

榜单用 `Mac-` 加成绩 ID 前十位作为代号。任何人仍可通过议题链接查看公开的提交账号。同一签名密钥和少见的硬件配置也可能关联多次成绩。

查看导出的文件后，可用仅能在本仓库创建议题的专用 GitHub 令牌直接发布。通过安全环境或凭据管理器设置 `LOCALBENCH_SUBMISSION_TOKEN`，勿写入命令参数或成绩文件。确认参数仅授权本次公开发帖。程序不会借用通用 GitHub 凭据或只读同步令牌。若请求中断，重试前请先查看 GitHub。

```sh
localbench community submit entry.json --acknowledge-public-account --json
```

如不希望使用自己的账号发布，可选择可信机构自建的复核收件箱。**项目未配置公共中转服务。** 先核实运营者和保留期限，再将英文示例中的 `--relay https://review.example.org/v1/submissions` 替换成真实地址。中转方可见 IP 和成绩，但不会收到 GitHub 账号、令牌或 Cookie。确认参数允许审核方后续用指定账号发帖。`queued` 代表进入队列，`duplicate` 代表同一 ID 已在队列。两者都不保证发布。

运营者可按英文示例运行 `python3 -m localbench.community_relay`。使用无发帖权限的独立账号和私有目录。通过可信 HTTPS 反向代理仅开放 `POST /v1/submissions`，配置访问控制、限流、请求大小限制并尽量少记录日志。禁止公开队列文件夹。默认容量为 500 份，每份不超过 4 KiB。服务拒绝重复 ID、凭据、多余字段和无效成绩，只保存通过校验的 JSON。人工复核后单独发布，按公示期限清理已处理文件，并提供按成绩 ID 私下更正和撤回的联系方式。

### 查看或合并成绩

```sh
localbench community list --import entry.json
localbench community list --json > shared-board.json
localbench community list --import shared-board.json
localbench community list --sync
```

查看和导入都能离线使用。也可导入成绩组成的 JSON 数组。导入时逐条校验，重新计算排名，忽略外部指定的来源，并统计拒收条数。JSON 格式损坏或文件过大会中止导入。输入文件和离线导入缓存分别限制为 4 MiB。公开索引独立存储。

查看命令只有在指定 `--sync` 时才访问 GitHub，通过 `api.github.com/repos/FLAMINGOFF/LocalBench/issues` 按更新时间升序读取，每页 50 项，持续读取到最后一页。默认匿名访问。遇到共享 IP 限流时，可为命令设置只读的 `LOCALBENCH_COMMUNITY_TOKEN`。凭据只发给固定 HTTPS 主机。拒绝重定向、重复页面及超过 4 MiB 的单页响应。单次连接超时为六秒。

首次同步建立完整索引。后续同步从上次更新时间前一分钟开始，纳入关闭记录，按议题编号替换编辑后的成绩。删除或转移的议题可能不再出现在变更流中，距上次完整扫描超过 24 小时后的首次同步会全量核对。公共工作流还会在删除和转移事件后全量核对。请求中断时保留上次完整索引。同步不会上传本地成绩。

### 独立复核、申诉与撤回

只有仍可排名且最后一项决定为授权独立复核人签署的 `reproduced`，才会显示官方复测标记。仅有可信提交者签名不足以获得标记。同一成绩 ID 合并为一条。相同芯片、内存及比较组复用逐轮时间证据时，最早的合格议题保留排名，其他不同 ID 的副本标为 `duplicate_evidence` 并暂停排名。

- **复核**。从成绩详情查看原议题，独立复测后另开证据议题，附上成绩 ID、参数、比较组、实测长度和脱敏数据。请勿发布提示词、完整报告或私钥。复核人可记录复测一致（`reproduced`）或争议（`disputed`）。进入争议后暂停公开排名。
- **申诉**。另开议题，引用有异议的决定并附独立证据。维护者记录 `appealed`。裁决必须由未签署原争议或维持决定的其他人签名。`upheld` 维持暂停，`reinstated` 解除人工暂停。自动异常标记和缺失证据仍会阻止排名。成绩页提供各项决定的证据链接。命令行的本地排名不读取网站复核登记表。
- **撤回**。关闭原议题，下次成功同步后即移除。如果已无法控制原议题，可请求维护者记录 `withdrawn` 签名决定，后续网站构建将移除该条目。已有下载、缓存和 Git 历史可能保留。更正时可关闭原议题，重新提交。

公开构建读取主分支 `scripts/site/registry.json`。维护者需将授权复核人的公钥指纹以逗号分隔，写入 `LOCALBENCH_REVIEWERS`，默认为空。复核人必须独立于提交者且披露利益冲突。程序拒绝同一签名密钥，但不同密钥本身无法证明来自不同人。合并前仍需维护者核查公开证据及复核人独立性。

在源码目录运行英文部分的命令即可本地签署提案，替换完整成绩摘要与独立证据议题编号。后续决定需传入 `--previous DECISION_ID`。将公开 JSON 提案提交审核，追加到登记表的 `reviews` 数组，不要提交 PEM 私钥。签名覆盖成绩 ID、操作、证据议题和上条决定摘要。决定链损坏、密钥未经授权或签名无效时构建停止。复核密钥与仅用于标记成绩提交者的 `LOCALBENCH_TRUSTED_KEYS` 相互独立。

### 签名与验证

签名完全自愿。可在客户端保存前选择 Ed25519 PEM 私钥，也可用终端。下例使用 OpenSSL 3 在新建私有目录中生成独立的未加密私钥。务必妥善保管，任何能读到该文件的人都能以此身份签名。

```sh
umask 077
mkdir "$HOME/.localbench-signing" && openssl genpkey -algorithm Ed25519 -out "$HOME/.localbench-signing/key.pem"
localbench community export RUN_ID --row 0 --sign-key "$HOME/.localbench-signing/key.pem" --out signed.json
localbench community list --import signed.json --json
```

私钥留在本机。分享时附带公钥，可能关联同一个人的多次提交。用下方命令查看公钥指纹，先通过独立渠道与签名者核实，再配置为可信。不要仅凭成绩随附的公钥建立信任。

```sh
python3 -c 'import base64,hashlib,json; print(hashlib.sha256(base64.b64decode(json.load(open("signed.json"))["signature"]["key"])).hexdigest())'
LOCALBENCH_TRUSTED_KEYS='REPLACE_WITH_VERIFIED_FINGERPRINT' localbench community list --json
```

去除 `id` 和 `signature` 后，按键排序、紧凑编码 JSON，再计算 SHA-256 得到 ID。对 `LocalBench community v3`、一个零字节和 32 字节 ID 顺序拼接后签名。公钥与签名用标准 Base64 编码。相同成绩有无签名都按同一 ID 去重。每次读取重新验签，忽略导入文件的复核标签，签名无效时拒收。缺少 `cryptography>=42` 时签名记录不排名。

`review` 区分 `unsigned` 未签名、`signed` 签名有效但未信任、`trusted` 已固定签名者指纹、`legacy` 旧版、`unavailable` 无法验签和 `flagged` 异常待复核。默认不信任任何签名者。`LOCALBENCH_TRUSTED_KEYS` 接受逗号分隔的公钥 SHA-256 指纹。签名证明内容与签名者相符，测量质量仍需独立复核。详见[离线复核包](insights.md#加入离线复核包)。

### v3 排名规则

v3 新增模型和引擎指纹，覆盖可获得的权重摘要、清单、分词器、模板、引擎版本或程序摘要、采样及批次设置。同名不足以进入同一排名组。另存逐轮生成速度、总耗时与首段等待的摘要，导出前核对均值。能耗有完整覆盖时可附每 token 能耗及功耗来源摘要。这些摘要可能让外界判断两条记录是否使用相同模型或配置。


保留 v2 的有效样本数、量化、测速来源、实测输入与输出长度均值及两份摘要。第一份按执行顺序汇总提示词指纹。第二份覆盖每轮实际输入长度、生成长度和缓存命中量，未知命中与零命中分开处理。任一轮缺少吞吐量时，省略可选的吞吐量均值。

参与排名的同组成绩要求配置、负载和长度指纹、量化、测速来源、实测长度与样本数一致，还需匹配 LocalBench 版本、模型标签、后端、上下文、请求输入与输出长度、重复次数、预热次数、并发设置和种子。参数扫描优先采用该行的实际设置。按平均生成速度从高到低排名，同速并列。只有一条记录时，第一名不代表有可比较的优势。

旧版 v1 和 v2 文件、缓存和 GitHub Issue 仍可查看，但不排名。仅限已识别 Apple M 系列芯片与内存、模型、运行引擎和量化明确的受管模型进入排名。测速来源为估算、混合或未知，实测长度不足、模型标签未知或缺少提示词指纹时也不排名。原生计数与服务器提供的速度分开比较。公开标签相同不能保证权重或分词器相同。查看本机趋势和已复核证据请阅读[硬件库说明](insights.md)。

请检查 `flags`。速度超过 100,000 token/s 或总耗时低于 0.1 毫秒时标为 `extreme_rate`。生成至少 16 个 token 且速度乘以总耗时不足首个 token 之后数量的 10% 时标为 `timing_mismatch`。同芯片、内存和对照组至少有五条合格记录时，低于中位数五分之一或超过五倍的记录标为 `cohort_outlier`。这些记录保留展示，暂不排名。请复跑并私下核对测量证据，发现错误时关闭或替换原 Issue。仅从 GitHub 同步的记录附带议题创建时间。

缓存目录为 `LOCALBENCH_HOME`，默认是 `~/.localbench`。离线导入保存在 `community-v1.json`，公开记录和同步计数保存在 `community-public.sqlite3`。退出应用后移除这两个缓存不会改变本机测试历史。

即使同次运行包含并发压力测试，性能测试仍逐条发送请求。榜单将性能测试的并发数记为 1。受管 GGUF 服务会在整个运行期间预留配置的并发槽位，因此榜单保留它的槽位数。
