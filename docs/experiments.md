# Cache, speculative decoding and retrieval / 缓存、推测解码与检索

[English](#english) · [简体中文](#简体中文) · [Local endpoints / 本机接口](endpoints.md)

## English

### Compare prefill, decoding and parallel work

```sh
localbench lab --backend gguf --model /models/target.gguf \
  --suite prefill --suite decode --input-tokens 1024 --output-tokens 256 \
  --batches 1,2,4 --temperature 0.3 --top-p 0.9 --top-k 40
localbench lab --backend openai --model local-chat --suite mixed --concurrencies 1,2,4
localbench lab --backend ollama-api --model model-a --model model-b --suite resident
localbench lab --backend gguf --model /models/target.gguf --suite soak --duration 28800 --repeat 1
localbench lab-resume RUN_ID --retry-rows 1,3
```

* **Prefill** requests one generated token. Compare backend input rates when reported, and first-text latency separately. **Decode** limits the input target to 128 tokens to emphasize generation. The output cap remains configurable. Early stops and missing server counters remain visible. **Startup** fits one prompt to the loaded tokenizer when available and replays it twice. Prompt fitting is outside both latency measurements. Explicit truncation or inconsistent input counts invalidate the result.
* **Batches** of 1–16 are real input arrays for embedding services. For performance, prefill and decode they are groups of simultaneous independent requests submitted to the service or managed GGUF process. The server controls internal scheduling. A batch setting cannot establish GPU batch size. Use `--concurrencies` for stress and mixed workloads. Mixed users arrive 25 ms apart and rotate through short chat, summarization, coding and creative writing. Each has a separate input and output budget.
* **Resident** submits one request per explicitly selected model, with two to eight models on existing local services. Use preloaded models. The host pressure guard stops local dispatch and closes client sockets on pressure. Shared services still control their own queues, memory and unloading. For Ollama the live listing must include every requested model before dispatch. The report checks again afterwards. Services without live residency evidence get unverified results even when replies succeed.
* **Endurance** runs until the current request finishes after the deadline, cancellation or a failure. Use 28800 seconds for eight hours or 86400 for 24 hours and set `--repeat 1`. Long runs use a deterministic uniform reservoir of at most 8192 successful requests across repeats per row. The windows retain exact request totals and completion token sums where known. When `sampled` is true, latency and throughput statistics describe the retained sample. A trend can have causes other than thermal throttling.
* **Sampling** defaults to temperature 0, top-p 1 and top-k 0. `--think` requests reasoning support. External services can ignore unsupported fields. Verify the model's capabilities before comparing. The `reasoning_fraction` and `visible_tps` metrics require a reported reasoning count. They use the reasoning share of completions and non-reasoning tokens per whole request second. For supported MoE files, `active_expert_fraction` is the configured routed experts per token divided by the total routed experts. It does not measure routing distribution.
* **Progress** uses `--json` for machine-readable case numbers, stage and elapsed-time updates. `--preview` opts into transient response fragments, capped at 4096 characters per stream of a repetition. Output can contain private text. Raw preview events stay out of the report and resume checkpoint. A resumed run requires a matching version, device and dataset. `--retry-rows` selects zero-based incomplete report rows. Omitting it retries all incomplete or missing work.

See [telemetry](telemetry.md) for power, latency percentiles, observed GGUF cache occupancy and memory trends.

### Measure cache precision and a draft model

Use an installed target GGUF and a compatible, usually smaller draft GGUF. Both paths should point to the first shard of a local model. The commands use the managed llama-server interface tested with b13171.

```sh
localbench lab --backend gguf --model /models/target.gguf \
  --suite performance --suite math --context 4096 \
  --kv-types f16,q8_0,q4_0 --repeat 3

localbench lab --backend gguf --model /models/target.gguf \
  --suite performance --context 4096 --output-tokens 256 \
  --draft /models/draft.gguf --repeat 3
```

The first command reopens the same model at three KV cache precisions. Each setting applies to both keys and values with Flash Attention enabled. Weight precision stays fixed. Pair a speed test with a scored task to see whether the answers change. The second command runs the same workload with and without the draft model. Combine both flags for a baseline and draft run at each cache precision. The draft uses its default F16 cache.

LocalBench hashes every shard and checks available memory before loading. The budget includes both models' weights and a conservative F16 allowance for both caches across all slots. The target estimate in `identity.kv_estimate_bytes` includes a two-byte scale per 32 values for Q8_0 and Q4_0. Actual allocations depend on the backend. Unknown attention dimensions or context limits block these experiments. Start with a context of 8192 or fewer tokens. A backend without the requested attention kernel or a draft with an incompatible vocabulary can fail to load.

In the JSON report, compare `identity.kv_type` with `identity.kv_active`. The latter comes from the server's cache allocation diagnostics. `draft_active` records evidence of speculative decoding initialization. Missing evidence stays unknown. LocalBench discards server logs. For each response with server counters, `draft_acceptance` is `accepted_tokens / draft_tokens`. Without a positive draft count the ratio is unavailable. A high acceptance rate can still come with slower generation, so compare measured generation speed, first-text latency and memory as well.

### Test embeddings and reranking

Connect to a trusted loopback API with a matching retrieval model already installed. Replace the example IDs and ports with your own. To try the report offline without any models, run the third command. It uses deterministic synthetic scores and timings.

```sh
localbench lab --backend openai --url http://127.0.0.1:8000/v1 \
  --model local-embed --suite embedding --repeat 3
localbench lab --backend openai --url http://127.0.0.1:8001/v1 \
  --model local-rerank --suite reranker --repeat 3
localbench lab --backend demo --model demo:a --suite embedding --suite reranker
```

Each repetition uses three English and three Chinese questions and twelve passages, including one same-topic distractor per question. The seed fixes the passage order.

* **Embedding** sends three batches of six texts to `POST /v1/embeddings` and ranks passages by cosine similarity. A missing, zero, nonfinite or inconsistent vector is an error.
* **Reranker** sends all twelve passages with each query to `POST /v1/rerank`. A 404 or 405 permits a retry at `/rerank` on the same service. The response must identify every document by index and provide a numeric relevance score.

Recall@1 is the fraction of questions with the correct passage ranked first. MRR is the mean reciprocal rank. Ties receive the worst tied rank. Five first-place answers out of six pass this small diagnostic. Use it as a quick check of the particular bilingual workload. Batch latency includes the local HTTP round trip. `items_s` counts texts for embeddings and query–passage pairs for reranking. The report saves measurements and ranks, omitting vectors and response bodies. An existing API controls its own logging and network access.

## 简体中文

### 比较预填充、解码和并行负载

上方命令依次演示分阶段测试、混合用户、多模型驻留、八小时持续测试及按行重试。请替换模型名、文件路径与运行 ID。

* **预填充**只请求生成一个 token。请分别查看后端输入速度和首段正文等待时间。**解码**将输入目标限制在 128 个 token 以内，输出上限可调。后端可能提前停止或缺少计数。**启动**会尽可能使用已载入的分词器拟合输入，再用相同文本冷、热各测一次。拟合过程单独排除。发现输入截断或两次输入计数不一致时，结果无效。
* **批大小**范围为 1–16。向量模型接收实际文本数组。性能、预填充和解码套件向本机服务或受管 GGUF 同时提交一组独立请求。内部调度由服务控制，不能据此推断 GPU 的批大小。压力和混合负载用 `--concurrencies` 扫描并发数。混合用户间隔 25 毫秒发起请求，轮换短对话、摘要、编程和创作，输入与输出预算随任务变化。
* **多模型驻留**需要显式选择 2–8 个已在本机服务中载入的模型，每个模型并行接收一条请求。发现内存压力时，客户端停止调度并断开连接。共享服务自行控制队列、内存及卸载。Ollama 会在请求前后检查驻留清单，缺少模型时不发起测试。其他服务若不能证明模型驻留，即使成功回复也保留未核实状态。
* **持续测试**运行到时限后的当前请求结束，遇取消或错误则提前停止。8 小时填写 28800 秒，24 小时填写 86400 秒，建议设 `--repeat 1`。每行在各轮中合计最多保留 8192 个成功请求，采用固定种子的均匀蓄水池抽样。窗口保留请求总数及已知的完整生成 token 计数。`sampled` 为真时，延迟与速度统计来自保留样本。速度下降本身无法确定温度原因。
* **采样**默认温度 0、top-p 1、top-k 0。`--think` 请求开启推理。外部服务可能忽略不支持的参数。仅在后端报告推理 token 数时计算推理占比 `reasoning_fraction`，以及非推理 token 数除以请求总秒数所得的 `visible_tps`。支持的 MoE 模型按配置计算每个 token 选用的路由专家数占总路由专家数的比例 `active_expert_fraction`。该指标无法反映实际路由分布。
* **进度与重试**可用 `--json` 获取题号、阶段与已用时间。`--preview` 会实时显示可能包含隐私的回复片段，每轮每个预览流最多 4096 个字符。预览正文不写入报告和恢复记录。恢复时核对版本、设备及数据集。`--retry-rows` 可选择未完成的报告行，序号从 0 开始。省略时重试全部未完成和缺失的测试。

分阶段功耗、首段正文等待百分位、GGUF 缓存占用与内存趋势见[遥测说明](telemetry.md)。

### 测试缓存精度与草稿模型

请准备已安装的目标 GGUF 和词表兼容的草稿 GGUF，通常可选更小的草稿模型。分片模型请指向第一片。上方两条 GGUF 命令使用受管 llama-server，已用 b13171 验证。

第一条命令依次用三种精度分配目标模型的 KV 缓存。K 和 V 使用相同格式，并启用 Flash Attention。模型权重精度保持不变。可同时运行速度与计分任务，观察精度变化对答案的影响。第二条命令用相同的输入分别测试原模型和启用草稿模型的版本。合用两个选项，会为每种缓存精度分别运行基线与推测解码。草稿模型沿用默认的 F16 缓存。

载入前，LocalBench 会对每个模型的全部分片计算哈希，预检两个模型的权重，并按全部并发槽位为两份缓存保守预留 F16 空间。报告的 `identity.kv_estimate_bytes` 是目标缓存估算值。Q8_0 和 Q4_0 每 32 个数计入两字节的缩放因子。实际分配取决于后端。缺少注意力维度或上下文上限时会停止实验。建议从不超过 8192 个 token 的窗口开始。后端缺少所需算子或草稿词表不兼容时，载入可能失败。

在 JSON 报告中，可对照请求格式 `identity.kv_type` 与后端分配缓存时报告的实际格式 `identity.kv_active`。`draft_active` 表示是否有推测解码初始化证据。没有证据时保留未知。服务日志会丢弃。若服务返回计数，每次请求的 `draft_acceptance` 为接受数 `accepted_tokens` 除以提议数 `draft_tokens`。提议数缺失或为零时不计算比率。接受率高也可能拖慢生成，请同时比较实际生成速度、首段正文等待时间和内存。

### 测试向量与重排

上方检索示例中的前两条命令连接本机回环服务。请替换为实际端口及已安装的向量或重排模型 ID。第三条命令使用合成数据和固定耗时，无需安装模型即可查看报告。

每轮使用三道英文题、三道中文题和十二段候选文本，每题有一段同主题干扰项。随机种子决定候选顺序。

* **向量**分三批向 `POST /v1/embeddings` 发送文本，每批六条，按余弦相似度排序。缺失、全零、非有限数值或维度不一致的向量会触发错误。
* **重排**对每道题调用 `POST /v1/rerank` 并提交全部十二段文本。若返回 404 或 405，则在同一服务的 `/rerank` 重试。响应必须为每段文本提供索引和数值相关性得分。

Recall@1 是正确文本排在第一位的题目占比，MRR 是正确名次倒数的平均值。并列时取最靠后的名次。六题中至少五题排在第一位即通过。这组小样本适合快速检查当前中英文负载。批次耗时包括本机 HTTP 往返。`items_s` 在向量任务中统计每秒文本数，在重排任务中统计每秒问题与文本配对数。报告保留测量值和名次，省略向量及响应正文。现有服务自行控制其日志和网络访问。
