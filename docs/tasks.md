# Specialist tasks / 专项评测

[English](#english) · [简体中文](#简体中文) · [Sample JSONL / 题库示例](../examples/sample.jsonl)

```sh
localbench lab --backend demo --model demo:a --suite math --suite custom \
  --dataset examples/sample.jsonl --repeat 3
localbench lab --backend demo --model demo:a --suite long --suite vision \
  --suite tools --suite agent --context 8192 --output-tokens 128
```

## English

Run these examples from the repository root. The demo sends scripted responses through the same graders, including the entire tool conversation. It measures no hardware. For inference, select a trusted local backend and an installed model with the capabilities required by your suites. The managed MLX and Ollama workers accept single text prompts. Vision, tools and agents require a compatible chat endpoint.

| Suite | Cases | What earns a pass |
| --- | ---: | --- |
| `math` | 8 | Return the numerical result for algebra, sequences, geometry, combinatorics, modular arithmetic and other word problems. |
| `logic` | 8 | Give the requested short answer for ordering, deduction, routes and constraints. |
| `code` | 8 | Trace Python, JavaScript and SQL, predict outputs for several inputs and identify complexity. The grader compares values without running generated code. |
| `long` | 4 | Recover three or five records in the requested order, follow a chain of references, or compute inventory value from separate records. |
| `vision` | 4 | Identify a color, locate a circle, find an empty grid cell and rank bar heights in generated 384 × 384 PNGs. |
| `tools` | 4 | Make exactly one requested function call with the right name, argument keys, types and values, with no prose. |
| `agent` | 3 | Complete two or three dependent calls in order, then return the correct delivery day, inventory or total price. |
| `custom` | 1–256 | Apply the rule in each local JSONL record. |

The tool simulator answers only predefined inventory, shipping and tracking requests from memory. It rejects unknown functions, extra arguments, parallel calls, repeated call IDs and skipped steps. A guessed final answer cannot pass. There is no shell, network service or filesystem tool available to the model.

### Long-context evidence

Choose a window with `--context` and keep `--output-tokens` at or below 256. Each document has distinct distractors and target records spaced across its length. LocalBench reserves 256 output tokens, then targets 98–100% of the remaining window using the backend's chat-template count. Without a tokenizer, the ASCII document uses an approximate byte budget.

To count a real result as verified, the template count must be in range, the backend must report the same number of input tokens and explicitly confirm there was no truncation. A conflicting effective context also invalidates the measurement. Otherwise the result is **unverified**, even for a correct answer. The grader keeps answer correctness separately. Two tokenizers can require different documents at the same tier.

### Write a dataset

Use one UTF-8 JSON object per nonblank line. Supply `prompt` and `expected` (or `answer`). An optional unique `id` can contain up to 64 letters, digits, underscores, periods or hyphens, starting with a letter, digit, underscore or hyphen. Omitted IDs follow file order. Unknown fields, duplicate JSON keys and invalid records reject the dataset before scoring.

| `rubric` | `expected` | Comparison |
| --- | --- | --- |
| `exact` (default) | String | Case-sensitive equality after trimming surrounding whitespace. |
| `contains` | String or array of strings | All substrings must occur, in any order. |
| `any_of` | Array of strings | One exact match. |
| `number` | Finite JSON number | A single decimal answer within the optional nonnegative absolute `tolerance`, default 0. |
| `json` | JSON value | Compare types and values recursively. Object key order is irrelevant. Array order matters. Duplicate keys fail. |

```json
{"id":"shape","prompt":"How many blue circles? Only an integer.","image":"figures/chart.png","rubric":"number","expected":3}
```

Use `image` for one local PNG or JPEG, or `images` for up to four. Supply your own image beside or below the dataset directory. Paths must be relative. URLs, parent traversal and symlinks are rejected. The JSONL file is limited to 4 MiB, each line to 64 KiB, each image to 4 MiB and 4096 pixels per side, and all image references to 16 MiB combined. Only use trusted files. The selected endpoint receives the prompt and image bytes, including any embedded metadata. The answer key and scoring rules stay in the evaluator. Custom scripts are unsupported.

## 简体中文

在仓库根目录执行页首命令即可试用。演示用预设回答走完整判题流程，包括多轮工具调用，不产生硬件实测数据。实测时请选择可信的本地后端和已安装的模型。受管 MLX 和 Ollama 工作进程仅接收单条文本消息。视觉、工具与多步任务需要支持相应能力的对话接口。

| 套件 | 题数 | 通过条件 |
| --- | ---: | --- |
| `math` | 8 | 给出代数、数列、几何、组合、模运算等问题的数值结果。 |
| `logic` | 8 | 按指定格式回答排序、条件推理、路径和约束问题。 |
| `code` | 8 | 阅读 Python、JavaScript 和 SQL，预测多组输入的输出并判断复杂度。只比较返回值，不执行模型生成的代码。 |
| `long` | 4 | 按指定顺序找回三条或五条记录，跨段追踪引用，或汇总多条记录计算库存价值。 |
| `vision` | 4 | 根据程序生成的 384 × 384 PNG 辨色、定位圆形、找出空格并按柱高排序。 |
| `tools` | 4 | 只调用一次正确的函数，参数名、类型和值均须匹配，不附说明。 |
| `agent` | 3 | 按顺序完成两至三次相互依赖的调用，再给出正确的送达日、库存或总价。 |
| `custom` | 1–256 | 根据本地 JSONL 各行指定的规则判题。 |

模拟工具只在内存中响应预定义的库存、运费和物流查询。函数未知、参数多余、并行调用、重复使用调用编号或跳过步骤均不通过。只猜对最后答案也无法通过。模型无法通过这些工具访问命令行、外部服务或文件系统。

### 长文验证

用 `--context` 选择窗口，`--output-tokens` 建议不超过 256。每篇文档包含分散在不同位置的目标记录和独立干扰项。程序预留 256 个输出 token，按包含对话模板的分词结果将剩余窗口填至 98%–100%。无法分词时按 ASCII 文档字节数近似填充。

实测需同时满足三项条件。模板计数达到目标区间，后端报告的输入 token 数与之吻合，且明确确认未截断。若实际窗口与请求值冲突，结果也无法验证。证据不足时，即便回答正确，长度仍标为**未验证**。判题器单独保留答案正误。同档位使用不同分词器时，文档长度和内容可能不同。

### 编写自定义题库

每个非空行写一个 UTF-8 JSON 对象，提供 `prompt` 和 `expected`（或 `answer`）。可选的唯一 `id` 最长 64 个字符，可以包含字母、数字、下划线、英文句点或连字符，不能以句点开头。未指定时按题目顺序分配编号。未知字段、重复键或无效题目会使整个题库无法通过检查。

| `rubric` | `expected` | 规则 |
| --- | --- | --- |
| `exact`（默认） | 字符串 | 去除首尾空白后逐字比较，区分大小写。 |
| `contains` | 字符串或字符串数组 | 必须包含全部指定片段，不限顺序。 |
| `any_of` | 字符串数组 | 完整匹配任一选项。 |
| `number` | 有限 JSON 数字 | 仅接受单个数值。可用非负 `tolerance` 设置绝对误差，默认为 0。 |
| `json` | JSON 值 | 递归比较类型和值。对象键顺序不限，数组元素顺序须一致，拒绝重复键。 |

```json
{"id":"shape","prompt":"图中有几个蓝色圆形？仅输出整数。","image":"figures/chart.png","rubric":"number","expected":3}
```

`image` 指定一张 PNG 或 JPEG，`images` 最多指定四张。请自行准备图片，使用题库所在目录或子目录下的相对路径。禁止网址、向上跳转和符号链接。题库上限 4 MiB，每行上限 64 KiB，单张图片上限 4 MiB、每边不超过 4096 像素，所有图片引用合计不超过 16 MiB。请只使用可信文件。所选端点会收到提示词和图片原始字节，包括图片内嵌的元数据。参考答案和判分规则由本地判题器保管。不支持自定义脚本。
