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

3. For offline exchange, share only `entry.json` with the intended recipient. For public submission, open the returned `url` in your browser. **Opening the link transmits the entry to GitHub** and may put it in browser history. Check the prefilled title and body, then submit the issue yourself. GitHub publicly associates the issue with your account. LocalBench never submits or requests credentials.

The entry contains a restricted model label, backend, LocalBench version, chip family, rounded memory in GiB, workload settings including the seed, mean timings and rates, and public content hashes. Unrecognized model labels become `other`. API-only runs use `Unknown` and zero for unverified server hardware. The entry omits paths, private model labels, account names, device IDs, run IDs, endpoints, keys, prompts and replies. Review the combination of fields for identifying details before sharing. The CLI wrapper includes your local destination path. Share the file itself.

### Browse or combine results

```sh
localbench community list --import entry.json
localbench community list --json > shared-board.json
localbench community list --import shared-board.json
localbench community list --sync
```

Listing and importing work offline. You can also import a JSON array of entries. The importer validates each entry, recomputes ranks, ignores supplied origin labels and counts rejected records. Invalid JSON or an oversized file stops the import. Keep each input and the local cache below 4 MiB.

Only `--sync` reads GitHub. It requests up to five pages of 50 recent open issues from `api.github.com/repos/FLAMINGOFF/LocalBench/issues` using HTTPS GET requests. These are anonymous by default. If a shared IP hits the anonymous quota, retry later or explicitly set `LOCALBENCH_COMMUNITY_TOKEN` for this command with read-only access to public issues. It is sent only to the fixed GitHub API host and excluded from the cache. Each connection has a six-second timeout. Redirects and responses over 4 MiB are rejected. No local results are sent. A failed refresh preserves the previous cache. A successful refresh replaces the GitHub part, retaining offline imports. Close your issue to remove it from future refreshes. Existing copies and GitHub history may remain.

### How ranks work in v2

Version 2 adds sample count, reported quantization, timing source, mean observed input and output lengths, and two digests. The first digest covers prompt fingerprints in execution order. The second covers each repetition's actual input length, generated length and cache hits, retaining unknown values separately from zero. Missing throughput in any repetition omits the optional throughput mean.

Ranked rows match on all these fields plus LocalBench version, model label, backend, context, requested input and output lengths, repetitions, warm-ups, concurrency setting and seed. Per-row settings take precedence in a sweep. Higher mean generation tokens per second ranks first. Equal rates share a rank. A rank of one for a single entry provides no comparative evidence.

Older v1 files, cached entries and GitHub issues remain readable without ranks. Estimated, mixed or unknown speed sources, missing length evidence, unknown model labels and missing prompt fingerprints also yield no rank. Reported native speeds and server-provided speeds are separate. Matching public labels cannot guarantee identical weights or tokenizers. See [hardware insights](insights.md) for local history and reviewed evidence.

Community data lives in `community-v1.json` under `LOCALBENCH_HOME` (default `~/.localbench`). Removing this cache clears both downloaded and imported entries, leaving benchmark history intact.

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

3. 离线交流时只分享 `entry.json`。如要公开提交，在浏览器打开返回的 `url`。**打开链接即会把成绩传给 GitHub**，浏览器也可能保留链接。核对预填的标题和正文，再自行提交 Issue。GitHub 会公开显示提交账号。LocalBench 不会代为发布，也不需要凭据。

文件包含受限的模型标签、后端、LocalBench 版本、芯片系列、取整后的 GiB 内存容量、含种子的测试设置、耗时和速度均值及公开字段的摘要。无法识别的模型标签显示为 `other`。仅通过 API 运行时，服务器硬件未核实，芯片显示 `Unknown`，内存记为零。文件不含路径、私有模型名、账号、设备标识、运行编号、服务地址、密钥、提示词或回答。分享前仍需确认字段组合是否可识别个人。命令行返回值含本机保存路径，请直接分享文件。

### 查看或合并成绩

```sh
localbench community list --import entry.json
localbench community list --json > shared-board.json
localbench community list --import shared-board.json
localbench community list --sync
```

查看和导入都能离线使用。也可导入成绩组成的 JSON 数组。导入时逐条校验，重新计算排名，忽略外部指定的来源，并统计拒收条数。JSON 格式损坏或文件过大会中止导入。输入文件和本机缓存分别限制为 4 MiB。

只有 `--sync` 会读取 GitHub。程序向 `api.github.com/repos/FLAMINGOFF/LocalBench/issues` 发送 HTTPS GET 请求（默认匿名），最多读取最近五页、每页 50 条开放的 Issue。共享网络触发匿名限额后，可稍后重试，或仅为同步命令设置只读公开 Issue 的 `LOCALBENCH_COMMUNITY_TOKEN`。该值仅发往固定的 GitHub API 主机，不写入缓存。单次连接超时为 6 秒，拒绝重定向和超过 4 MiB 的响应。同步不会上传本地成绩。失败时保留原缓存，成功时替换 GitHub 部分，离线导入的记录会保留。关闭 Issue 后，新同步的榜单将移除该条目，已有副本和 GitHub 历史仍可能存在。

### v2 排名规则

v2 增加有效样本数、量化、测速来源、实测输入与输出长度均值及两份摘要。第一份按执行顺序汇总提示词指纹。第二份覆盖每轮实际输入长度、生成长度和缓存命中量，未知命中与零命中分开处理。任一轮缺少吞吐量时，省略可选的吞吐量均值。

参与排名的同组成绩要求以上字段一致，还需匹配 LocalBench 版本、模型标签、后端、上下文、请求输入与输出长度、重复次数、预热次数、并发设置和种子。参数扫描优先采用该行的实际设置。按平均生成速度从高到低排名，同速并列。只有一条记录时，第一名不代表有可比较的优势。

旧版 v1 文件、缓存和 GitHub Issue 仍可查看，但不排名。测速来源为估算、混合或未知，实测长度不足、模型标签未知或缺少提示词指纹时也不排名。原生计数与服务器提供的速度分开比较。公开标签相同不能保证权重或分词器相同。查看本机趋势和已复核证据请阅读[硬件库说明](insights.md)。

社区缓存为 `LOCALBENCH_HOME` 下的 `community-v1.json`，默认目录为 `~/.localbench`。移除该缓存会清空同步和离线导入的条目，保留本机测试历史。

即使同次运行包含并发压力测试，性能测试仍逐条发送请求。榜单将性能测试的并发数记为 1。受管 GGUF 服务会在整个运行期间预留配置的并发槽位，因此榜单保留它的槽位数。
