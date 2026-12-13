# Local models and API endpoints / 本机模型与接口

[English](#english) · [简体中文](#简体中文) · [Tasks / 专项评测](tasks.md)

| `--backend` | Default API base / 默认接口 | Model / 模型 |
| --- | --- | --- |
| `lmstudio` | `http://127.0.0.1:1234/v1` | LM Studio |
| `llama.cpp` | `http://127.0.0.1:8080/v1` | Running llama-server / 已启动的 llama-server |
| `omlx` | `http://127.0.0.1:8000/v1` | oMLX |
| `openai` | `http://127.0.0.1:8000/v1` | Local OpenAI-compatible API / 兼容 OpenAI 的本机服务 |
| `ollama-api` | `http://127.0.0.1:11434/v1` | Running Ollama / 已启动的 Ollama |
| `gguf` | Private port / 独立端口 | Local GGUF file / 本地 GGUF 文件 |

## English

### Use a running server

Start a trusted local inference service and load a local model. Substitute the ID returned by its `GET /v1/models` endpoint for `my-model`. Set `--url` to the actual API base if its port differs. For example, some llama-server releases listen on port 9931. If authentication is required, set `LOCALBENCH_API_KEY` in the caller's environment. Keep credentials out of commands, URLs and reports.

```sh
localbench lab --backend lmstudio --model my-model --suite performance --repeat 3
localbench lab --backend llama.cpp --url http://127.0.0.1:9931/v1 \
  --model my-model --suite stress --concurrency 2
```

Only loopback IPs and `localhost` are accepted. LocalBench connects directly without following redirects or using proxy variables. It rejects remote image URLs and accepts inline PNG, JPEG or WebP data up to 16 MiB each. Only function tools are accepted. An existing service controls its own model sources, logging, memory and network traffic. LocalBench cannot verify its offline status or prevent that service from forwarding requests. Use trusted local-only services and installed weights. The classic managed Ollama workflow has separate offline checks.

### Run a GGUF file

```sh
localbench lab --backend gguf --model "/absolute/path/model-Q4_K_M.gguf" \
  --suite performance --suite math --context 8192 --timeout 300
```

Choose the first file of a split GGUF. LocalBench verifies all parts, hashes their bytes in order, inspects GGUF v2/v3 metadata, and checks available memory for the requested slots before launch. The quantization label and nominal bit width come from the file type. Individual tensors may have different precision.

The executable search order is an explicit absolute `LOCALBENCH_LLAMA_SERVER` override, the app's bundled llama-server if present, then `PATH`. Use a compatible build such as b13171. LocalBench requests offline mode, a private loopback port, a random API key, automatic GPU-layer selection and no prompt caching or context shifting. It monitors memory pressure and shuts down only its own server. LocalBench never downloads missing models. Use an already configured vision service for multimodal tasks.

### Interpret the numbers

Streaming requests ask for usage counters. An HTTP 400, 422 or 501 rejection permits one non-streaming retry within the same deadline. Interrupted streams are never replayed. Non-streaming answers have no first-text measurement. A server-reported generation rate has source `server`. When only completion counts are available, `estimated` means (completion tokens − 1) divided by the time between the first and last visible text chunks. Buffering can distort this estimate. Hidden reasoning, tool calls, a single visible chunk or missing counts prevent estimation.

llama.cpp and GGUF can use `/apply-template` and `/tokenize` to count a single text turn with its chat template. For managed GGUF the adapter can cross-check that count against reported prompt usage and the live slot window from `/props`. Other services may lack these controls. Missing evidence stays unknown.

## 简体中文

### 连接运行中的服务

先启动可信的本地推理服务并载入已安装的模型。将上方命令的 `my-model` 替换为 `GET /v1/models` 返回的模型 ID。实际端口与表格不同时，用 `--url` 指定接口根地址。部分版本的 llama-server 默认端口为 9931。需要认证时通过启动环境的 `LOCALBENCH_API_KEY` 提供密钥。请勿把密钥写入命令、地址或报告。

客户端只接受回环 IP 和 `localhost`，直接连接，忽略代理变量并拒绝重定向。图像仅接受内联的 PNG、JPEG 或 WebP 数据，每张最多 16 MiB。禁止远程图片链接，工具仅支持函数调用。现有服务自行控制模型来源、日志、内存和网络。LocalBench 无法验证它是否离线，也无法阻止服务转发请求。请使用可信且只做本地推理的服务。常规计划中的受管 Ollama 另有离线验证。

### 直接运行 GGUF

按上方 GGUF 示例指定本地绝对路径。分片模型请选择第一片。启动前会检查分片是否齐全，按顺序对文件内容计算 SHA-256，读取 GGUF v2/v3 元数据，并按并发槽位预检内存。量化名称与标称位宽来自文件类型，实际张量可能采用混合精度。

优先使用 `LOCALBENCH_LLAMA_SERVER` 指定的绝对路径，其次查找应用内置的 llama-server，再从 `PATH` 中查找。请使用 b13171 等兼容版本。受管服务使用离线模式、独立回环端口、随机密钥及自动 GPU 层分配，关闭提示缓存和窗口滑动。运行时监测内存压力，退出时仅回收本次启动的服务。缺少权重时不会下载。视觉任务请使用已配置好视觉模型的本机服务。

### 理解测量结果

流式请求会要求后端返回用量计数。若收到 HTTP 400、422 或 501，在原时限内最多重试一次非流式请求。中途断流不会重发。非流式回答不记录首段正文等待。生成速度来源 `server` 表示服务端实测值。`estimated` 用生成 token 数减一，再除以首个和末个可见文本块的时间差，可能受合并发送影响。发现隐藏思考、工具调用、只有一个可见文本块或缺少计数时，不做该估算。

llama.cpp 和受管 GGUF 可借助 `/apply-template` 与 `/tokenize` 计算含模板的单轮输入。受管 GGUF 还可结合 `/props` 的实际单槽窗口与后端输入计数核对完整性。其他服务可能缺少这些能力，证据不足时保留未知。
