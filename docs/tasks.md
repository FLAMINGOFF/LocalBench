# Specialist tasks / 专项评测

[English](#english) · [简体中文](#简体中文) · [Sample JSONL / 题库示例](../examples/sample.jsonl)

```sh
localbench lab --backend demo --model demo:a --suite math --suite custom \
  --dataset examples/sample.jsonl --repeat 3
localbench lab --backend demo --model demo:a --suite long --suite vision \
  --suite tools --suite agent --context 8192 --output-tokens 128
localbench lab --backend demo --model demo:a --suite hallucination \
  --suite instruction --suite structured --suite memory --limit 0
```

## English

Run these examples from the repository root. The demo sends scripted responses through the same graders, including the entire tool conversation. It measures no hardware. For inference, select a trusted local backend and an installed model with the capabilities required by your suites. The managed MLX and Ollama workers accept single text prompts. Vision, tools, agents and multi-turn memory require an appropriate chat endpoint.

The 1,512 built-in cases come from seeded task families. The first count below is the default sample, the second is the full bank. Use `--limit 0` for the full bank, or `--limit N` for the first N cases up to the available size. The same seed yields the same prefix. Repeating a run measures variation on the same cases.

| Suite | Cases | What earns a pass |
| --- | ---: | --- |
| `math` | 8 / 216 | Return the numerical result for algebra, sequences, geometry, combinatorics, modular arithmetic and other word problems. |
| `logic` | 8 / 216 | Give the requested short answer for ordering, deduction, routes and constraints. |
| `code` | 8 / 216 | Trace Python, JavaScript and SQL, predict outputs for several inputs and identify complexity. The grader compares values without running generated code. |
| `long` | 4 / 108 | Recover three or five records in the requested order, follow a chain of references, or compute inventory value from separate records. |
| `vision` | 4 / 108 | Identify a color, locate a circle, find an empty grid cell and rank bar heights in generated 384 × 384 PNGs. |
| `tools` | 4 / 108 | Make exactly one requested function call with the right name, argument keys, types and values, with no prose. |
| `agent` | 3 / 108 | Complete two or three dependent calls in order, then return the correct delivery day, inventory or total price. |
| `hallucination` | 8 / 108 | Give the supported value or answer UNKNOWN when evidence is missing or contradictory. |
| `instruction` | 8 / 108 | Respect transformations, order, delimiters, line breaks, case and zero padding. |
| `structured` | 8 / 108 | Return the requested JSON. Record syntax validity, structure and answer correctness separately. |
| `memory` | 6 / 108 | Recall or update information after three preceding exchanges, including distractions and reversals. |
| `custom` | Local selection | Apply the rule in each local JSONL record. |

The hallucination rate counts unsupported nonempty answers other than UNKNOWN among responses scored for grounding. A mistaken abstention fails accuracy. Read both metrics together. This narrow check uses supplied evidence and exact values, so extra prose can count as an unsupported answer. JSON structure checks keys, nesting, scalar types and array lengths.

The simulator uses predefined inventory, shipping, tracking, transit, library and forecast records in memory. It rejects unknown functions, extra arguments, parallel calls, repeated call IDs and skipped steps. A guessed final answer cannot pass. There is no shell, network service or filesystem tool available to the model.

### Long-context evidence

Choose a window with `--context` and keep `--output-tokens` at or below 256. Each document has distinct distractors and target records spaced across its length. LocalBench reserves 256 output tokens, then targets 98–100% of the remaining window using the backend's chat-template count. Without a tokenizer, the ASCII document uses an approximate byte budget.

To count a real result as verified, the template count must be in range, the backend must report the same number of input tokens and explicitly confirm there was no truncation. A conflicting effective context also invalidates the measurement. Otherwise the result is **unverified**, even for a correct answer. The grader keeps answer correctness separately. Two tokenizers can require different documents at the same tier.

### Import licensed benchmark data

Supply a local labelled copy you have the right to use. LocalBench distributes no third-party questions, downloads no datasets and executes no dataset scripts. Use UTF-8 JSONL, a JSON array or a headed CSV/TSV with one physical line per record. Files can contain up to 250,000 records and 4 GiB, with 8 MiB per line. JSON arrays are limited to 64 MiB. The runner hashes the selected records and images before the first run and verifies them again before dispatch. Use `--limit` for a subset. Omit it to select every supplied record.

```sh
localbench lab --backend demo --model demo:a --suite custom \
  --format gsm8k --dataset /path/to/test.jsonl --limit 20
```

These adapters use local rubrics. Report the selected rows, seed and rubric when sharing scores. They cannot establish official leaderboard results.

| `--format` | Required fields and scoring |
| --- | --- |
| `mmlu-pro` | `question`, `options`, `answer` or zero-based `answer_index`. Match the option letter. |
| `c-eval`, `cmmlu` | `question` / `Question`, option columns A–D, `answer` / `Answer`. Match the letter. |
| `gsm8k` | `question`, `answer`. Match the final number after #### ignoring reference grouping commas. |
| `math-500` | `problem`, `answer`. Normalize LaTeX spacing and boxes, compare simple rational numbers. No general symbolic algebra. |
| `longbench` | `context`, `input`, `answers`. Compare normalized exact alternatives. No task-specific summarization metric. |
| `ruler` | `input`, `outputs`. Require every target as a complete word or phrase. Imported documents retain their supplied length. |
| `bfcl` | A single user `question`, `function` schemas and `ground_truth` or `possible_answer` in the same record. Join label files by ID first. Compare parallel calls without regard to order, accepted argument alternatives and no-call cases. No live services or multi-turn BFCL simulation. |
| `mmbench` | `question`, `image`, A–D columns and `answer`. Optional `hint`. Match the letter. Supports compact TSV references to earlier image indices. |
| `ocrbench` | `question`, `image` or `image_path`, `answer` or `answers`. Accept a reference substring after whitespace and case normalization. Both image formats accept local PNG/JPEG paths or inline base64. |
| `humaneval`, `mbpp` | HumanEval requires `prompt`, `entry_point`, `test`. MBPP requires `text` or `prompt`, plus `test_list`. Return a complete, import-free pure function. |

For the two Python datasets, add `--judge-image` with a trusted, locally installed Linux Python image pinned by digest. The runner closes its inference client before judging. Only simple assertions such as `assert candidate([1, 2]) == 3` and boolean checks translate to literal inputs. Unsupported logic such as loops, setup code or calls in arguments leaves the whole item unverified. The grader sends just the inputs and generated function to the isolated Docker judge. The parent compares typed outputs. Without a verified judge or in demo mode, code execution remains unverified.

### Write a dataset

The default `jsonl` format accepts 1–256 questions. Use one UTF-8 JSON object per nonblank line. Supply `prompt` and `expected` (or `answer`). An optional unique `id` can contain up to 64 letters, digits, underscores, periods or hyphens, starting with a letter, digit, underscore or hyphen. Omitted IDs follow file order. Unknown fields, duplicate JSON keys and invalid records reject the dataset before scoring.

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

在仓库根目录执行页首命令即可试用。演示用预设回答走完整判题流程，包括多轮工具调用，不产生硬件实测数据。实测时请选择可信的本地后端和已安装的模型。受管 MLX 和 Ollama 工作进程仅接收单条文本消息。视觉、工具、智能体和多轮记忆任务需要支持相应能力的对话接口。

内置题库按种子生成 1,512 个不同题目。下表题数依次为默认抽样数和全量数。用 `--limit 0` 运行完整题库，或用 `--limit N` 取前 N 题，最多取到题库上限。同一种子保持前缀一致。`--repeat` 重测同批题目以估计波动，不增加不同题目的数量。

| 套件 | 题数 | 通过条件 |
| --- | ---: | --- |
| `math` | 8 / 216 | 给出代数、数列、几何、组合、模运算等问题的数值结果。 |
| `logic` | 8 / 216 | 按指定格式回答排序、条件推理、路径和约束问题。 |
| `code` | 8 / 216 | 阅读 Python、JavaScript 和 SQL，预测多组输入的输出并判断复杂度。只比较返回值，不执行模型生成的代码。 |
| `long` | 4 / 108 | 按指定顺序找回三条或五条记录，跨段追踪引用，或汇总多条记录计算库存价值。 |
| `vision` | 4 / 108 | 根据程序生成的 384 × 384 PNG 辨色、定位圆形、找出空格并按柱高排序。 |
| `tools` | 4 / 108 | 只调用一次正确的函数，参数名、类型和值均须匹配，不附说明。 |
| `agent` | 3 / 108 | 按顺序完成两至三次相互依赖的调用，再给出正确的送达日、库存或总价。 |
| `hallucination` | 8 / 108 | 仅根据给定记录作答，信息缺失或冲突时答 UNKNOWN。 |
| `instruction` | 8 / 108 | 按指令完成转换，匹配顺序、分隔符、换行、大小写和补零。 |
| `structured` | 8 / 108 | 按要求输出 JSON，分别记录语法、字段结构与答案正误。 |
| `memory` | 6 / 108 | 带入前三轮真实问答，处理更新、干扰和撤销后回忆指定信息。 |
| `custom` | 本地选集 | 根据本地 JSONL 各行指定的规则判题。 |

幻觉率统计给定材料题中无依据回答所占比例，非空且不受记录支持的回答计入分子，明确作答 UNKNOWN 的除外。错误弃答仍影响正确率，应结合两项指标阅读。此处按指定格式逐字核对，额外解释可能算作无依据回答。JSON 结构校验包括字段名、嵌套、基本类型和数组长度。

模拟工具只在内存中响应预定义的库存、运费、物流、交通、图书和天气查询。函数未知、参数多余、并行调用、重复使用调用编号或跳过步骤均不通过。只猜对最后答案也无法通过。模型无法通过这些工具访问命令行、外部服务或文件系统。

### 长文验证

用 `--context` 选择窗口，`--output-tokens` 建议不超过 256。每篇文档包含分散在不同位置的目标记录和独立干扰项。程序预留 256 个输出 token，按包含对话模板的分词结果将剩余窗口填至 98%–100%。无法分词时按 ASCII 文档字节数近似填充。

实测需同时满足三项条件。模板计数达到目标区间，后端报告的输入 token 数与之吻合，且明确确认未截断。若实际窗口与请求值冲突，结果也无法验证。证据不足时，即便回答正确，长度仍标为**未验证**。判题器单独保留答案正误。同档位使用不同分词器时，文档长度和内容可能不同。

### 导入许可允许的本地基准数据

仅使用有权使用、已有答案标注的本地副本。程序不附带或下载第三方题目，也不执行基准附带的脚本。支持 UTF-8 JSONL、JSON 数组和带表头的 CSV/TSV。行式文件每条记录占一个物理行，每行至多 8 MiB。文件上限 4 GiB、25 万条记录，JSON 数组上限 64 MiB。首次运行前冻结所选记录和图片摘要，派题前逐条复查。可用 `--limit` 指定前若干条，省略时使用整个外部题库。

```sh
localbench lab --backend demo --model demo:a --suite custom \
  --format gsm8k --dataset /path/to/test.jsonl --limit 20
```

以下是本项目的本地判分口径。公开结果时请注明选集、种子和判分规则，不能当作官方榜单成绩。

| `--format` | 字段与规则 |
| --- | --- |
| `mmlu-pro` | `question`、`options`、`answer` 或从 0 开始的 `answer_index`。匹配选项字母。 |
| `c-eval`、`cmmlu` | `question` 或 `Question`，A–D 列，`answer` 或 `Answer`。匹配选项字母。 |
| `gsm8k` | `question`、`answer`。提取 #### 后的最终数字并去除参考答案中的千位分隔符。 |
| `math-500` | `problem`、`answer`。规范化 LaTeX 空白和方框，支持简单有理数等价，不做通用代数推导。 |
| `longbench` | `context`、`input`、`answers`。规范化后精确匹配任一参考答案，不计算摘要等任务的官方专用指标。 |
| `ruler` | `input`、`outputs`。每个目标须作为完整词或短语出现。外部文档保持原长度。 |
| `bfcl` | 单轮用户 `question`、`function` 定义、`ground_truth` 或 `possible_answer`，标签独立时需先按 ID 合并。支持乱序并行调用、参数备选值和无需调用题。不连接真实工具或模拟多轮 BFCL。 |
| `mmbench` | `question`、`image`、A–D、`answer`，可选 `hint`。匹配选项字母，支持 TSV 引用前面行的图片编号。 |
| `ocrbench` | `question`、`image` 或 `image_path`、`answer` 或 `answers`。忽略大小写并规范化空白后查找参考片段。两种视觉题库均支持本地 PNG/JPEG 路径或内嵌 base64。 |
| `humaneval`、`mbpp` | 前者用 `prompt`、`entry_point`、`test`，后者用 `text` 或 `prompt`，另加 `test_list`。要求模型只输出一个完整、无导入的纯函数。 |

两种 Python 题库均需用 `--judge-image` 指定可信、本机已有、按摘要锁定的 Linux Python 镜像。程序先关闭推理客户端，再将简单断言（如 `assert candidate([1, 2]) == 3`）或布尔检查转为字面量输入。有循环、初始化代码或参数中调用函数等不支持的逻辑时，整题标为未验证。仅把输入和候选函数送入隔离容器，由父进程检查输出类型和值。缺少可靠隔离环境或使用演示时，代码执行结果保持未验证。

### 编写自定义题库

默认 `jsonl` 格式接收 1–256 题。每个非空行写一个 UTF-8 JSON 对象，提供 `prompt` 和 `expected`（或 `answer`）。可选的唯一 `id` 最长 64 个字符，可以包含字母、数字、下划线、英文句点或连字符，不能以句点开头。未指定时按题目顺序分配编号。未知字段、重复键或无效题目会使整个题库无法通过检查。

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
