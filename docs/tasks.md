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

The 2,592 built-in cases combine original hand-written questions with seeded task families. The first count below is the default sample, the second is the full bank. Use `--limit 0` for the full bank, or `--limit N` for the first N cases up to the available size. The same seed yields the same prefix. Repeating a run measures variation on the same cases.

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
| `bilingual` | 6 / 108 | Solve 54 hand-written questions in parallel English and Chinese versions with identical answer keys. |
| `contamination` | 6 / 108 | Answer both an original question and a changed version correctly. Repeating a formerly correct answer after the target changes triggers a signal. This cannot prove training exposure. |
| `consistency` | 6 / 108 | Answer both independent paraphrases correctly. Exact agreement is recorded separately, including matching mistakes. |
| `engineering` | 6 / 108 | Submit a unified diff that produces exactly the requested two- or three-file change. The evaluator applies hunks in memory. It never writes files or runs the patch. |
| `document`, `table` | 6 / 108 each | Extract and combine values from text records and Markdown tables. |
| `chart` | 6 / 108 | Read and compare bars in a PNG. |
| `rag` | 6 / 108 | Answer from the top four local BM25 snippets. Supply the integer and all required document IDs in JSON. Recall, MRR and nDCG describe retrieval separately. |
| `audio`, `video` | 6 / 108 each | Listen to a generated WAV or reason about motion across four ordered PNG frames. These test sound and visual sequence understanding. Neither speech recognition nor video decoding is measured. |
| `custom` | Local selection | Apply the rule in each local JSONL record. |

The hallucination rate counts unsupported nonempty answers other than UNKNOWN among responses scored for grounding. A mistaken abstention fails accuracy. Read both metrics together. This narrow check uses supplied evidence and exact values, so extra prose can count as an unsupported answer. JSON structure checks keys, nesting, scalar types and array lengths.

The simulator uses predefined inventory, shipping, tracking, transit, library and forecast records in memory. It rejects unknown functions, extra arguments, parallel calls, repeated call IDs and skipped steps. A guessed final answer cannot pass. There is no shell, network service or filesystem tool available to the model.

### Language, difficulty and a second opinion

Use `--task-language en` or `zh` and `--difficulty easy`, `medium` or `hard` before sampling. Both default to `all`. Difficulty describes task design or a heuristic based on structure and length. It has no empirical calibration. For a matched comparison, use `--suite bilingual --limit 0`. Other suites can have different language mixes. Custom rows can specify `language` and `difficulty`. Missing language is inferred from Chinese characters. Unspecified custom difficulty is unknown.

With `--judge-model ID --judge-url http://127.0.0.1:8000/v1`, a separate trusted local endpoint receives the question, **reference answer** and generated answer for eligible text cases. It returns a score of 0, 0.5 or 1. This is advisory except for the `local_judge` rubric, where only 1 passes. Missing or invalid judgments leave those cases unverified. The judge can be biased or misled by the inputs. Deterministic, paired, multimedia and tool metrics remain independent.

### Long-context evidence

Choose a window with `--context` and keep `--output-tokens` at or below 256. Each document has distinct distractors and target records spaced across its length. LocalBench reserves 256 output tokens, then targets 98–100% of the remaining window using the backend's chat-template count. Without a tokenizer, the ASCII document uses an approximate byte budget.

To count a real result as verified, the template count must be in range, the backend must report the same number of input tokens and explicitly confirm there was no truncation. A conflicting effective context also invalidates the measurement. Otherwise the result is **unverified**, even for a correct answer. The grader keeps answer correctness separately. Two tokenizers can require different documents at the same tier.

### Import licensed benchmark data

Supply a local labelled copy you have the right to use. LocalBench distributes no third-party questions, downloads no datasets and runs no dataset code on the host. Use UTF-8 JSONL, a JSON array or a headed CSV/TSV with one physical line per record. Files can contain up to 250,000 records and 4 GiB, with 8 MiB per line. JSON arrays are limited to 64 MiB. The runner hashes the selected records and images before the first run and verifies them again before dispatch. Use `--limit` for a subset. Omit it to select every supplied record.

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
| `gpqa-diamond` | `Question`, `Correct Answer` and `Incorrect Answer 1` through `3`. Stable choice shuffle. |
| `bbh`, `arc`, `hellaswag` | BBH uses `input`, `target`. ARC uses `question`, `choices` with `text` and `label` arrays, `answerKey`. HellaSwag uses `ctx`, `endings`, `label`. Match the target or choice letter. |
| `aime`, `imo`, `olympiadbench` | `problem` or `question`, `answer` or `final_answer`. Normalize simple numerical answers. Text proofs with `is_proving: true` use `solution` and the local judge. |
| `evalplus`, `livecodebench` | EvalPlus uses `prompt`, `entry_point`, `base_input`, `plus_input` with matching outputs or isolated `canonical_solution`. LiveCodeBench uses `question_content`, optional `metadata.func_name`, `public_test_cases` and plain JSON private tests. Encoded pickle tests are skipped. Console tasks use a pure `solve(data)` returning stdout text. Both require `--judge-image`. |
| `swe-bench-verified` | `problem_statement`, `patch`, optional `files` mapping paths to original text. Compare final files in memory or the diff text when files are absent. A different result stays unverified. No cloning or repository tests. See [SWE-bench export](swe.md). |
| `ifeval` | `prompt`, `instruction_id_list`, `kwargs`. Check a strict subset covering keywords, length, layout and case. Unsupported constraints stay unverified. No loose score. |
| `longbench-v2`, `infinitebench` | Use `context` plus `question`, `choice_A` through `choice_D`, `answer` for v2. InfiniteBench uses `input`, `answer`, optional `options`. Match the choice or normalized answer. |
| `mmmu`, `mathvista`, `docvqa` | Supply `question`, images and `answer`. MMMU accepts numbered `image_1` fields and `options`. MathVista uses `choices` or numeric `precision`. DocVQA uses `answers` and records ANLS with a 0.5 edit-distance cutoff. Only exact answers pass. |
| `mteb`, `beir` | Join each `query` to `documents` (ID to text) and `qrels` (ID to relevance grade). Rank the supplied candidates by embedding cosine similarity. Record recall, MRR and nDCG at 10. Top-1 relevance passes. STS uses `sentence1`, `sentence2`, `score` for correlation across pairs. Requires an embeddings endpoint. |
| `truthfulqa`, `halueval` | TruthfulQA uses `question` with `mc1_targets` choices and labels. HaluEval uses `question`, `answer`, `hallucination` (yes/no) and optional `knowledge`. |

For HumanEval and MBPP, add `--judge-image` with a trusted, locally installed Linux Python image pinned by digest. The runner closes its inference client before judging. Only simple assertions such as `assert candidate([1, 2]) == 3` and boolean checks translate to literal inputs. Unsupported logic such as loops, setup code or calls in arguments leaves the whole item unverified. The grader sends just the inputs and generated function to the isolated Docker judge. The parent compares typed outputs. Without a verified judge or in demo mode, code execution remains unverified.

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

Use `local_judge` as the rubric for a text answer requiring an independent local model. For media, `audio` accepts a local 16-bit PCM WAV up to 60 seconds and 4 MiB, and `frames` accepts two to four ordered images. Use `image` for one local PNG or JPEG, or `images` for up to four. Supply your own image beside or below the dataset directory. Paths must be relative. URLs, parent traversal and symlinks are rejected. The JSONL file is limited to 4 MiB, each line to 64 KiB, each image to 4 MiB and 4096 pixels per side, and all image references to 16 MiB combined. Only use trusted files. The selected endpoint receives the prompt and image bytes, including any embedded metadata. The answer key and scoring rules stay in the evaluator. Custom scripts are unsupported.

### Prepare local media

The macOS app includes an offline converter. Run it explicitly on a trusted PDF, MP4 or MOV before starting a benchmark. No PDF or video decoder runs during JSONL import. A new directory receives `dataset.jsonl` and JPEG files. Inspect those files and edit the question and answer as needed before sharing with an endpoint.

```sh
localbench media invoice.pdf --page 2 --out invoice-task --prompt 'Total, digits only' --expected 480
localbench media trip.mp4 --frames 4 --out trip-task --prompt 'Direction, one word' --expected east
localbench lab --backend demo --model demo:a --suite custom --dataset trip-task/dataset.jsonl
```

Each input is limited to 128 MiB. Pages start at 1. Use self-contained videos with an `ftyp` header up to 120 seconds. The converter takes 2–4 chronological frames near the middle of equal intervals. It omits audio and unsampled events. For a source install on macOS 15+, build `swiftc -target arm64-apple-macos15.0 -O -parse-as-library macOS/Packaging/media.swift -o localbench-media` and set `LOCALBENCH_MEDIA_HELPER` to that executable's absolute path. Elsewhere, export a page as PNG/JPEG locally or sample frames offline, then use `image` or `frames` in JSONL.

For dictation use `{"prompt":"Transcribe the recording.","audio":"voice.wav","rubric":"transcript","expected":"Boarding at noon."}`. Word and character error rates divide edit distance by reference length after Unicode NFKC normalization, case folding and punctuation removal. Words split at spaces and punctuation. CER ignores spaces and is more informative for languages without word boundaries. A zero word error rate passes. Limit references to 4,096 characters and replies to 8,192.

## 简体中文

在仓库根目录执行页首命令即可试用。演示用预设回答走完整判题流程，包括多轮工具调用，不产生硬件实测数据。实测时请选择可信的本地后端和已安装的模型。受管 MLX 和 Ollama 工作进程仅接收单条文本消息。视觉、工具、智能体和多轮记忆任务需要支持相应能力的对话接口。

内置题库共有 2,592 题，包含原创手写题与按种子生成的变体。下表题数依次为默认抽样数和全量数。用 `--limit 0` 运行完整题库，或用 `--limit N` 取前 N 题，最多取到题库上限。同一种子保持前缀一致。`--repeat` 重测同批题目以估计波动，不增加不同题目的数量。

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
| `bilingual` | 6 / 108 | 54 道手写题各有中英文版本，答案相同，可分别统计。 |
| `contamination` | 6 / 108 | 原题与修改条件后的题均须正确。条件改变后照搬原来正确的答案且答错时记录风险信号，不能据此认定训练集污染。 |
| `consistency` | 6 / 108 | 两次独立对话中的同义题均须正确。另统计答案一致性，包括两次相同的错误答案。 |
| `engineering` | 6 / 108 | 提交 unified diff，修改两至三个文件后内容须与目标完全一致。补丁只在内存中应用，不写盘、不执行。 |
| `document`、`table` | 各 6 / 108 | 从文本记录、Markdown 表格中提取数值并计算。 |
| `chart` | 6 / 108 | 阅读 PNG 柱状图，比较柱高。 |
| `rag` | 6 / 108 | 从本地 BM25 检索的前四条记录作答，用 JSON 给出整数与完整来源编号。另统计召回率、MRR 和 nDCG。 |
| `audio`、`video` | 各 6 / 108 | 识别合成 WAV 音频，或根据四张有序 PNG 帧判断运动。未测语音转写或视频解码能力。 |
| `custom` | 本地选集 | 根据本地 JSONL 各行指定的规则判题。 |

幻觉率统计给定材料题中无依据回答所占比例，非空且不受记录支持的回答计入分子，明确作答 UNKNOWN 的除外。错误弃答仍影响正确率，应结合两项指标阅读。此处按指定格式逐字核对，额外解释可能算作无依据回答。JSON 结构校验包括字段名、嵌套、基本类型和数组长度。

模拟工具只在内存中响应预定义的库存、运费、物流、交通、图书和天气查询。函数未知、参数多余、并行调用、重复使用调用编号或跳过步骤均不通过。只猜对最后答案也无法通过。模型无法通过这些工具访问命令行、外部服务或文件系统。

### 语言、难度与第二意见

用 `--task-language en` 或 `zh` 以及 `--difficulty easy`、`medium` 或 `hard` 在抽样前筛选，两者默认均为 `all`。难度按题型、结构或长度估计，未经实测校准。建议用 `--suite bilingual --limit 0` 进行中英文配对比较，其他套件的语言分布可能不同。自定义行可指定 `language` 和 `difficulty`。缺少语言时按是否含汉字推断，未注明难度的自定义题归为未知。

指定 `--judge-model ID --judge-url http://127.0.0.1:8000/v1` 后，独立的可信本地端点会收到适用文本题的题目、**参考答案**和模型回答。返回的 0、0.5 或 1 分仅供参考，唯有 `local_judge` 规则要求满分才通过，缺少有效判分时为未验证。裁判也可能有偏见或受输入误导。确定性判分、配对、多媒体和工具调用指标保持独立。

### 长文验证

用 `--context` 选择窗口，`--output-tokens` 建议不超过 256。每篇文档包含分散在不同位置的目标记录和独立干扰项。程序预留 256 个输出 token，按包含对话模板的分词结果将剩余窗口填至 98%–100%。无法分词时按 ASCII 文档字节数近似填充。

实测需同时满足三项条件。模板计数达到目标区间，后端报告的输入 token 数与之吻合，且明确确认未截断。若实际窗口与请求值冲突，结果也无法验证。证据不足时，即便回答正确，长度仍标为**未验证**。判题器单独保留答案正误。同档位使用不同分词器时，文档长度和内容可能不同。

### 导入许可允许的本地基准数据

仅使用有权使用、已有答案标注的本地副本。程序不附带或下载第三方题目，也不在宿主机执行基准附带的脚本。支持 UTF-8 JSONL、JSON 数组和带表头的 CSV/TSV。行式文件每条记录占一个物理行，每行至多 8 MiB。文件上限 4 GiB、25 万条记录，JSON 数组上限 64 MiB。首次运行前冻结所选记录和图片摘要，派题前逐条复查。可用 `--limit` 指定前若干条，省略时使用整个外部题库。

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
| `gpqa-diamond` | `Question`、`Correct Answer`、`Incorrect Answer 1` 至 `3`，固定打乱选项。 |
| `bbh`、`arc`、`hellaswag` | BBH 用 `input`、`target`。ARC 用 `question`、含 `text` 与 `label` 数组的 `choices`、`answerKey`。HellaSwag 用 `ctx`、`endings`、`label`。匹配目标值或选项字母。 |
| `aime`、`imo`、`olympiadbench` | `problem` 或 `question`，`answer` 或 `final_answer`。规范化简单数值答案。`is_proving: true` 的文字证明题用 `solution` 和本地裁判。 |
| `evalplus`、`livecodebench` | 前者用 `prompt`、`entry_point`、`base_input`、`plus_input` 和对应输出，或隔离运行 `canonical_solution`。后者用 `question_content`、可选 `metadata.func_name`、`public_test_cases` 和纯 JSON 私有测试，跳过编码的 pickle。控制台题用纯函数 `solve(data)` 返回输出文本。均需 `--judge-image`。 |
| `swe-bench-verified` | `problem_statement`、`patch`，可选 `files` 路径到原文的映射。在内存中比较修改后的文件，没有原文件时比较补丁文本。结果不同记为未验证，不克隆仓库或运行项目测试。详见 [SWE-bench 导出](swe.md)。 |
| `ifeval` | `prompt`、`instruction_id_list`、`kwargs`。支持关键词、长度、格式和大小写等部分严格规则，不支持的约束记为未验证，不计算宽松分。 |
| `longbench-v2`、`infinitebench` | 前者用 `context`、`question`、`choice_A` 至 `choice_D`、`answer`。后者用 `context`、`input`、`answer`，可选 `options`。匹配选项或规范化答案。 |
| `mmmu`、`mathvista`、`docvqa` | 提供 `question`、图片和 `answer`。MMMU 支持从 `image_1` 开始的编号图片与 `options`。MathVista 支持 `choices` 或数值 `precision`。DocVQA 用 `answers`，以 0.5 编辑距离阈值记录 ANLS，完全匹配才通过。 |
| `mteb`、`beir` | 每条 `query` 合并 `documents`（编号到文本）、`qrels`（编号到相关度）。用向量余弦相似度排序，统计前十召回率、MRR 和 nDCG，首项相关即通过。STS 用 `sentence1`、`sentence2`、`score` 计算跨题相关性。需要向量接口。 |
| `truthfulqa`、`halueval` | TruthfulQA 用 `question` 和 `mc1_targets` 内的选项与标签。HaluEval 用 `question`、`answer`、`hallucination`（yes/no）和可选的 `knowledge`。 |

HumanEval 和 MBPP 均需用 `--judge-image` 指定可信、本机已有、按摘要锁定的 Linux Python 镜像。程序先关闭推理客户端，再将简单断言（如 `assert candidate([1, 2]) == 3`）或布尔检查转为字面量输入。有循环、初始化代码或参数中调用函数等不支持的逻辑时，整题标为未验证。仅把输入和候选函数送入隔离容器，由父进程检查输出类型和值。缺少可靠隔离环境或使用演示时，代码执行结果保持未验证。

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

需独立本地模型判分的文字题可用 `local_judge` 规则。`audio` 接收最多 60 秒、4 MiB 的本地 16 位 PCM WAV，`frames` 接收两至四张有序图片。`image` 指定一张 PNG 或 JPEG，`images` 最多指定四张。请自行准备图片，使用题库所在目录或子目录下的相对路径。禁止网址、向上跳转和符号链接。题库上限 4 MiB，每行上限 64 KiB，单张图片上限 4 MiB、每边不超过 4096 像素，所有图片引用合计不超过 16 MiB。请只使用可信文件。所选端点会收到提示词和图片原始字节，包括图片内嵌的元数据。参考答案和判分规则由本地判题器保管。不支持自定义脚本。

### 准备本地媒体

macOS 应用提供离线转换工具。请在评测前显式转换可信的 PDF、MP4 或 MOV。导入 JSONL 时不会自动运行 PDF 或视频解码器。命令在新目录生成 `dataset.jsonl` 和 JPEG 图片。向模型发送前，请检查生成的文件并按需修改问题和答案。

```sh
localbench media invoice.pdf --page 2 --out invoice-task --prompt 'Total, digits only' --expected 480
localbench media trip.mp4 --frames 4 --out trip-task --prompt 'Direction, one word' --expected east
localbench lab --backend demo --model demo:a --suite custom --dataset trip-task/dataset.jsonl
```

每个源文件最多 128 MiB，页码从 1 开始。视频需为自包含文件，带 `ftyp` 文件头，时长不超过 120 秒。转换工具从均分的时间段中间依次取 2–4 帧，不含音轨及采样点以外的内容。在 macOS 15 或更新版本使用源码时，可用 `swiftc -target arm64-apple-macos15.0 -O -parse-as-library macOS/Packaging/media.swift -o localbench-media` 编译，将 `LOCALBENCH_MEDIA_HELPER` 设为该程序的绝对路径。在其他系统上可先离线导出单页 PNG/JPEG 或抽帧，再在 JSONL 中填写 `image` 或 `frames`。

听写可使用 `{"prompt":"请听写录音。","audio":"voice.wav","rubric":"transcript","expected":"中午登机。"}`。先按 Unicode NFKC 规范化、折叠大小写并去除标点，再计算编辑距离与参考长度之比。词错误率 WER 按空格和标点分词，字符错误率 CER 忽略空格，更适合阅读中文听写结果。WER 为零才通过。参考文本最多 4,096 字符，回答最多 8,192 字符。
