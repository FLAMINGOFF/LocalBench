# Benchmark Lab · 评测实验室

[English](#english) · [简体中文](#简体中文) · [Backend matrix / 后端](endpoints.md) · [Tasks / 题库](tasks.md) · [Leaderboard / 排行榜](community.md)

```sh
alias localbench='/Applications/LocalBench.app/Contents/MacOS/localbench'
localbench lab --backend demo --model demo:a --model demo:b --suite performance \
  --suite stress --repeat 5 --warmup 1 --concurrency 4 --out reports
localbench lab --backend demo --model demo:a --suite math --suite logic --suite code \
  --suite long --suite vision --suite tools --suite agent --suite custom \
  --dataset examples/sample.jsonl --repeat 2
localbench lab-models --backend lmstudio
localbench lab --backend lmstudio --model my-model --suite performance --repeat 10 \
  --input-tokens 512 --output-tokens 128 --context 8192 --seed 42 --json
localbench lab-history
localbench lab-show RUN_ID --out reports
```

## English

Run the JSONL example from the repository root. Replace `my-model` with a local server's model ID and `RUN_ID` with the history key. In the app, **评测实验室** opens the same runner. The synthetic demo uses scripted timing and grader inputs without communicating with a model.

- **Batching** — Add up to 64 models on one backend. Each model runs all selected suites before the next model starts. Only `stress` overlaps requests. Managed workers are released between models. A pre-existing server owns its weights, memory budget, caching and unloading. It may serve other clients or route requests elsewhere.
- **Quantizations** — Select a named variant such as `Example-8B-Q4_K_M.gguf` and use `--quant-sweep`. The scan checks sibling GGUF files, MLX folders or known model IDs for precision suffixes like Q8_0, 4bit or FP16. Keep parameter size, family and revision in the name. Matching names cannot establish identical training or templates. Review the identities, actual token counts and workload digests. Use the classic quantization plan for stricter identity checks.
- **Performance** — The runner varies the input by seed, round and slot. The tokenizer, where available, fits the prompt plus template to the target. Otherwise input size is approximate. `--output-tokens` caps generation and models may stop early. `performance` and `stress` exclude warm-up waves. TTFT measures client time to first nonblank text. Native or server token rates and estimates from visible streaming time have different semantics. Missing measurements stay missing. Throughput divides completed output tokens by measured wall time for each wave. P50/P95 use successful request durations. Check error rates separately.
- **Statistics** — Each round contributes one mean per metric. Error and accuracy rates use attempted and judged cases respectively. The 95% percentile interval uses 2,000 deterministic bootstrap resamples of the available round means. Fewer than two rounds give no interval. Short runs, autocorrelation, cache effects and thermal drift limit interpretation. These intervals describe run-to-run variability on the selected cases.
- **Storage** — The Lab stores results in `~/.localbench/lab.sqlite3` under `LOCALBENCH_HOME` if supplied. `--json` streams start, progress and end events. `lab-show` reads the saved report, including case IDs, hashes, verdicts, model details and per-request measurements. Reports omit question bodies, images and raw replies. Review names and metadata before sharing. Stopping preserves completed rows. Lab sessions do not support classic resume or scheduling.
- **Hardware limits** — With incomplete capacity evidence, managed runs allow eligible supervised checks up to 8,192 tokens per slot. The requested context for a pre-existing service is a workload setting. The service must already support that context. Read [capacity rules](capacity.md) and [long-task verification](tasks.md#long-context-evidence) before interpreting a tier.

## 简体中文

JSONL 示例从仓库根目录运行。请将 `my-model` 替换为服务返回的模型 ID，将 `RUN_ID` 替换为历史中的运行编号。客户端的**评测实验室**使用相同的执行程序。合成演示采用预设的时间和判题输入，不调用模型。

- **批量队列**　同一后端最多添加 64 个模型。当前模型完成所有选定任务后才切到下一个模型，只有 `stress` 会同时发出多个请求。受管进程在换模型时释放。已有服务自行管理显存、缓存和卸载，也可能同时为其他客户端服务或转发请求。
- **多量化对比**　选择名称含量化信息的模型，如 `Example-8B-Q4_K_M.gguf`，再加 `--quant-sweep`。自动发现会匹配同目录的 GGUF、MLX 文件夹或已知模型 ID 中的 Q8_0、4bit、FP16 等标识。名称中应保留模型家族、参数规模和修订版本。名称相近不能证明训练版本和模板一致。请核对身份、实际 token 数和任务摘要，严格对照可选经典量化计划。
- **性能与并发**　按种子、轮次和并发槽生成不同输入。能调用分词器时，按套用模板后的长度拟合目标，否则输入长度为近似值。`--output-tokens` 是上限，模型可能提前结束。测速与压力测试剔除预热轮。TTFT 统计客户端到首段非空正文的等待。原生、服务端速率与按可见流时间估算的速率口径有别，缺失指标留空。每轮吞吐量为成功请求生成的 token 总数除以整轮耗时，P50/P95 统计成功请求延迟，请同时参考错误率。
- **统计区间**　每轮每个指标贡献一个均值。错误率以尝试数为分母，正确率以可判定数为分母。对有效轮均值做 2,000 次固定种子的有放回重采样，取 95% 百分位区间。少于两轮不显示区间。区间只描述所选题目上的轮间波动，轮数过少、缓存、温度变化和轮间相关性都会影响解读。
- **历史与隐私**　默认保存在 `~/.localbench/lab.sqlite3`，可用 `LOCALBENCH_HOME` 更换目录。`--json` 逐行输出开始、进度和结束事件。`lab-show` 可读取题号、摘要、判定、模型信息和单次请求指标。报告不包含题面、图片和回答原文，分享前仍需检查名称和元数据。停止可保留已完成的行。实验室不支持经典任务的续跑和排程。
- **硬件边界**　容量证据不全时，受管模型仅允许符合条件、有人值守的每槽最高 8,192 token 测试。已有服务需自行配置足够的上下文。解释长文成绩前请查看[容量规则](capacity.md)及[长度验证说明](tasks.md#简体中文)。
