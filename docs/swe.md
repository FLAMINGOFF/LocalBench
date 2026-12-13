# SWE-bench Verified

[English](#english) · [简体中文](#简体中文) · [Lab](lab.md)

## English

Use a local copy of the Verified test split. Each record needs the original `instance_id`, `problem_statement` and reference `patch`. You can also supply `files`, an object mapping relative paths to source text. LocalBench presents the issue and supplied files to your model. The local reference check uses the reference patch separately. A different answer can still fix the issue. Only the external harness can determine its test outcome.

### Export generated patches

```sh
localbench lab --backend openai --model local-coder --suite custom \
  --format swe-bench-verified --dataset /data/verified.jsonl \
  --repeat 1 --output-tokens 4096 --swe-predictions ./predictions.jsonl
```

Use a single real model and configuration, one repetition and a new destination. Without `--swe-predictions` no predictions file is written. Exported patches can contain private source and untrusted code. The file is created with owner-only permissions. LocalBench refuses to overwrite a file. A resumed run does not inherit export permission.

The JSONL has one record per selected issue, containing `instance_id`, `model_name_or_path` and `model_patch`. The model field uses `localbench-` plus the run ID to avoid disclosing a local path. LocalBench strips Markdown fences and preceding prose. An answer without a recognizable diff header produces an empty patch. The local run report retains the count, model alias and SHA-256 of the export. The benchmark never applies patches to a repository or launches the [SWE-bench evaluation harness](https://www.swebench.com/SWE-bench/guides/evaluation/).

### Inspect a harness report

After separately evaluating that predictions file on the matching dataset and split with the official harness, read its aggregate `results.json` locally.

```sh
localbench swe-summary ./results.json --predictions ./predictions.jsonl --json
```

The summary checks the single run alias, unique instance IDs, submitted selection, empty patches, status sets and reported totals. The resolved fraction uses all submitted instances, including errors and empty patches. `incomplete` counts dataset instances outside the submission. Compare `predictions_sha256` with the saved Lab row's `swe_predictions.sha256`. The harness report does not authenticate a patch or its author. Matching IDs alone cannot establish that a report came from those exact patch bytes. This command reads files only and leaves benchmark scores unchanged.

## 简体中文

请使用本地 Verified 测试集。每行需要原始 `instance_id`、问题描述 `problem_statement` 和参考补丁 `patch`。可选的 `files` 对象将相对路径映射到源码文本。模型接收问题和所提供的文件。参考补丁单独用于本地比对。不同的补丁也可能正确修复问题，是否通过测试需由外部评测工具判断。

### 导出生成的补丁

使用上方第一条命令，选择一个真实模型、一个配置、一次重复和新的目标文件。默认不保存预测补丁。显式指定 `--swe-predictions` 后才会生成含潜在私有源码与不可信代码的 JSONL，仅当前用户可读写。已有文件不会被覆盖。恢复运行不继承导出授权。

每个选中的问题对应一行，包含 `instance_id`、`model_name_or_path` 和 `model_patch`。模型字段使用 `localbench-` 加本次运行 ID，避免泄露本地路径。导出时会移除 Markdown 代码围栏和补丁前的说明。没有可识别差异头的回答记为空补丁。报告保留导出数量、模型别名和文件 SHA-256。LocalBench 不会向仓库应用补丁，也不会启动官方评测工具。

### 核对评测结果

在独立环境中使用官方工具和对应测试集评估同一份预测文件后，用上方第二条命令读取汇总文件 `results.json`。

该命令核对单一运行别名、唯一问题 ID、实际提交范围、空补丁、各类结果集合及数量。解决率分母为全部提交，包含错误和空补丁。`incomplete` 表示测试集中没有提交预测的问题数。可将输出中的 `predictions_sha256` 与本地报告行的 `swe_predictions.sha256` 比较。官方汇总文件不对补丁或作者进行认证，问题 ID 相同也无法证明评估时的补丁内容完全一致。此命令仅读取本地文件，不改变原始评测分数。
