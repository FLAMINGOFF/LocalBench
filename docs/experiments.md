# Cache, speculative decoding and retrieval / 缓存、推测解码与检索

[English](#english) · [简体中文](#简体中文) · [Local endpoints / 本机接口](endpoints.md)

## English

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
