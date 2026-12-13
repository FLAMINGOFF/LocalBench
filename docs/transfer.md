# Private workbooks and backups · 私人题库与备份

[English](#english) · [简体中文](#简体中文) · [README](../README.md)

## English

### Prepare a workload

Save UTF-8 JSONL in `mine.jsonl`. Use up to 256 records in 4 MiB, at most 64 KiB per line. Each line takes a prompt or up to 18 alternating user and assistant messages. A final assistant turn is discarded. Add a trusted `expected` string to score a case. Without a reference, the task measures completion and stays outside accuracy.

```jsonl
{"prompt":"What is 12 plus 7? Return digits only.","expected":"19"}
{"messages":[{"role":"user","content":"My code word is maple."},{"role":"assistant","content":"Understood."},{"role":"user","content":"Repeat the code word."}]}
```

```sh
localbench workload mine.jsonl --json
localbench workload mine.jsonl --out private.jsonl
localbench lab-audit --suite custom --dataset private.jsonl --json
localbench lab --backend demo --model demo:a --model demo:b --suite custom \
  --dataset private.jsonl --limit 0 --repeat 1 --retain-cases
```

Check the preview and then inspect every line before selecting a model. The preview contains up to three examples. Matching prompts and histories are deduplicated. Pattern filtering covers common credentials, URLs, email addresses, home paths and some phone numbers. It can miss secrets and alter intended answers. The demo tests the workflow only.

### Compare answers

```sh
localbench review-list --json
localbench review RUN_ID --json
localbench review RUN_ID SECOND_ID --filter math --limit 10 --json
localbench review RUN_ID --mark ANSWER_KEY --verdict uncertain --note "Check the units"
localbench review RUN_ID --out private-answers.jsonl
```

Replace the IDs and use `groups[].answers[].key` for one answer. The decisions `pass`, `fail`, `uncertain` and `clear` are manual annotations. They leave benchmark scores unchanged. Classic runs need `plan --retain-raw` in advance. For empirical difficulty use `localbench lab-calibrate RUN_A RUN_B RUN_C --json` with comparable graded runs covering at least three distinct real models. See [question design](tasks.md).

### Move history

```sh
localbench backup --out "$HOME/LocalBench-private.zip"
localbench restore "$HOME/LocalBench-private.zip" --into "$HOME/LocalBench-restored"
LOCALBENCH_HOME="$HOME/LocalBench-restored" localbench lab-history --all
```

Finish active runs first. Choose a new archive and a new destination. The ZIP contains SQLite snapshots plus opted-in reviews and marks. It is **unencrypted**. Restore checks the manifest, digests and databases before publishing the new directory. Use only a trusted backup. To keep using the new location, set `LOCALBENCH_HOME` when launching the CLI or choose the restored folder in the Mac app. Reconnect models and services separately. Keep the old data until you have checked the new copy.

## 简体中文

### 准备与复测

按上面的 `mine.jsonl` 示例制作 UTF-8 文件。最多 256 题、文件 4 MiB、单行 64 KiB。可提供单条 `prompt`，或从 user 开始、交替排列的最多 18 条消息。末尾的助手回复会被丢弃。只有提供可信的 `expected` 才计准确率，无答案题保留完成情况。

先用 `localbench workload mine.jsonl --json` 预览，再用 `--out private.jsonl` 保存新文件。预览最多三题。相同历史和问题会去重。常见密钥、网址、邮箱、用户路径和部分电话会被替换，仍可能漏掉敏感信息或改变题义。请在送入模型前检查完整文件。按上面第一组命令审计题库并尝试合成回放。

### 人工复核

实验室须在运行前指定 `--retain-cases`，经典测试用 `plan --retain-raw`。按上面第二组命令用 `review-list` 获取运行编号，在 `review` 的 `groups[].answers[].key` 中选取单份答卷。支持并排查看、筛选、导出、标记通过 `pass`、未通过 `fail`、不确定 `uncertain` 或清除 `clear`。人工意见独立于原评分。要校准题目难度，请用 `lab-calibrate` 传入至少三个不同真实模型的可比、有客观评分的记录，详见[题库说明](tasks.md#简体中文)。

### 迁移记录

先结束运行，再按上面第三组命令选择新文件备份并恢复至新目录。ZIP **未加密**，含 SQLite 快照、主动留存的答卷和标记。恢复时校验清单、摘要与数据库。只恢复可信备份。CLI 用 `LOCALBENCH_HOME` 切换，客户端可在恢复后选择启用新目录。模型文件和服务需另行配置。确认新目录可用前请保留原始记录。
