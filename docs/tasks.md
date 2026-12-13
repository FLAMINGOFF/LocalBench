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

The 14,868 built-in cases combine original hand-written questions with seeded task families. The first count below is the default sample, the second is the full bank. Use `--limit 0` for the full bank, or `--limit N` for the first N cases up to the available size. The same seed and protocol version yield the same prefix. Repeating a run measures variation on the same cases.

| Suite | Cases | What earns a pass |
| --- | ---: | --- |
| `math` | 8 / 1008 | Compute answers for 18 families from algebra and discounts to grid paths and modular arithmetic. |
| `logic` | 8 / 1008 | Trace constraints, time, order, queues, graph edges and deductions. |
| `reading` | 6 / 1008 | Resolve references and reconcile corrections or exceptions in short passages. |
| `culture` | 6 / 1008 | Match Chinese literature, landmarks, festivals, idioms, science and other facts. Answer by letter. The bank reuses factual associations in both directions and in contrast questions. |
| `english` | 6 / 1080 | Choose the right English form, entailment, vocabulary or applied reasoning result. |
| `code` | 8 / 504 | Trace Python, JavaScript, C, Rust and SQL. Return one JSON value. |
| `coding` | 6 / 1008 | Generate a single pure Python function. Each case includes 15 checks with empty, signed, duplicate, boundary and random inputs. Requires `--judge-image`. |
| `long` | 4 / 864 | 216 multi-target retrieval and 648 cross-record reasoning questions. |
| `vision` | 4 / 108 | Locate, identify or count shapes in 384 × 384 PNGs. |
| `tools` | 4 / 108 | Make one exact call with no prose. |
| `multitool` | 6 / 648 | Complete three to five calls, passing exact identifiers, then provide a final answer. |
| `agent` | 3 / 432 | Complete three to eight calls including conditional rebooking, capped rebates and receipt inspection. |
| `hallucination` | 8 / 1008 | Give the supported value or UNKNOWN for missing or contradictory evidence. |
| `instruction` | 8 / 1008 | Respect transformations, ordering, case, delimiters and padding. |
| `structured` | 8 / 108 | Return JSON. Record syntax validity, shape and values separately. |
| `memory` | 6 / 108 | Track changes across three preceding exchanges. |
| `bilingual` | 6 / 108 | Solve 54 individually authored Chinese and English question pairs. |
| `contamination` | 6 / 108 | Solve the original and a counterfactual. Repeating a previously correct answer when it becomes wrong triggers a signal. Training exposure cannot be established from this. |
| `consistency` | 6 / 108 | Solve both independent paraphrases. Matching mistakes count toward agreement only. |
| `engineering` | 6 / 432 | Submit a unified diff producing the target two- or three-file change. Checks final text in memory. Formatting differences can fail. No patch runs on the host. |
| `document`, `table` | 6 / 108 each | Extract and combine values from claim records and Markdown tables. |
| `chart`, `ocr` | 6 / 1008 each | Read labelled bars or rasterized numeric records, then extract or combine the values. |
| `rag` | 6 / 648 | Retrieve real documentation excerpts, answer and supply all necessary source IDs. |
| `audio`, `video` | 6 / 108 each | Listen to synthetic tones or track motion through four ordered frames. |
| `custom` | Local selection | Apply the rule in each local JSONL record. |

The hallucination rate counts unsupported nonempty answers other than UNKNOWN among responses scored for grounding. A mistaken abstention fails accuracy. Read both metrics together. This narrow check uses supplied evidence and exact values, so extra prose can count as an unsupported answer. JSON structure checks keys, nesting, scalar types and array lengths.

The simulator uses predefined dispatch, reservations, billing and library records in memory. It rejects unknown functions, extra arguments, parallel calls, repeated call IDs and skipped steps. A guessed final answer cannot pass. There is no shell, network service or filesystem tool available to the model.

### Language, difficulty and a second opinion

Use `--task-language en` or `zh` and `--difficulty easy`, `medium` or `hard` before sampling. Both default to `all`. Difficulty describes task design or a heuristic based on structure and length. It has no empirical calibration. All suites except `english` are parallel Chinese/English banks with shared answers and pair IDs. The 14,868 cases include 6,894 pairs plus 1,080 English items. For complete pairs select both languages and use `--limit 0`. Some small samples can end mid-pair. Custom rows can specify `language` and `difficulty`. Missing language is inferred from Chinese characters. Unspecified custom difficulty is unknown.

With `--judge-model ID --judge-url http://127.0.0.1:8000/v1`, a separate trusted local endpoint receives the question, **reference answer** and generated answer for eligible text cases. It returns a score of 0, 0.5 or 1. This is advisory except for the `local_judge` rubric, where only 1 passes. Missing or invalid judgments leave those cases unverified. The judge can be biased or misled by the inputs. Deterministic, paired, multimedia and tool metrics remain independent.

### Daily tasks and private review

```sh
localbench task-pack daily --out daily
localbench lab --backend demo --model demo:a --suite custom --dataset daily/dataset.jsonl
localbench task-pack authored --category translation --out languages
localbench task-pack concealed --limit 32 --out private-quiz
localbench task-compare daily/dataset.jsonl --against languages/dataset.jsonl
localbench task-review daily/dataset.jsonl --out review.jsonl
```

`task-pack daily` creates a separate 96-item custom dataset. The 84 individually written tasks include 48 translations across Chinese, English, Japanese and Korean. Four original messages each appear in 12 translation directions. Six generated image tasks and six generated inventory tasks round out the set. `authored` excludes generated tasks. These packs have not undergone independent human review. The static 14,868-case catalogue count is unchanged.

| `--category` | Scoring |
| --- | --- |
| `writing`, `translation` | A local judge compares the response to a sample reference. Equivalent phrasing is acceptable. No judge leaves the result unverified. Translation language tags denote the target. |
| `office`, `documents`, `knowledge`, `data` | Check schedules, policy exceptions, linked personal notes and numerical analysis against short exact answers. Personal notes are fictional examples. |
| `programming` | Match constrained Python, SQL and JavaScript repairs, refactors and regression checks. Formatting matters. See `coding` for execution tests. |
| `agent` | A temporary SQLite ledger loses the first transfer to a concurrent reservation. The agent must read again, recalculate, retry, then check its receipt. The evaluator reopens the database to verify the committed change. Tools can only perform these operations. The workspace is discarded. |
| `memory` | Three live exchanges precede the recall question. Custom `followups` accepts up to eight additional text turns for objective text rubrics. |
| `multimodal` | Send actual numeric images, charts and shape grids from the local pack. |

Repeat `--category` to combine categories. `--limit` selects a subset in rotating category order. For real inference, choose a backend with the required image, history and tool support or split categories into separate packs. Each authored row includes `explanation`, a rationale or review criterion kept out of the tested model's prompt. Review sheets contain sensitive text.

Edit the exported review sheet before applying it. Keep IDs and digests. Give every entry one `decision` of `accept`, `correct` or `reject`. A correction requires an edited `prompt`, `expected` or `explanation`. Corrections and rejections both require a `note`. Apply creates a new validated dataset with copied local media and a decision log. The source stays unchanged. The label `user_reviewed` records your attestation.

```sh
localbench task-review-apply daily/dataset.jsonl --decisions review.jsonl --out revised
localbench task-compare revised/dataset.jsonl --embedding-url http://127.0.0.1:8080/v1 --embedding-model MODEL
localbench task-score private-quiz --run RUN_ID --model MODEL
```

`task-compare` screens one bank for near duplicates or two for overlap. The default uses character trigram Jaccard similarity. Supplying both embedding flags sends only prompt text to the specified local embedding service and computes cosine similarity. The default threshold is 0.85. Up to 512 rows per input are considered, 256 by default. The output contains hashes and scores. Similarity is a review signal. Templates, different media or shared instructions can cause false positives.

`concealed` samples fresh counterfactual pairs with system randomness. Keep `key.jsonl` private. Share only `dataset.jsonl`, which has no references. Run the latter using `--suite custom --retain-cases`. Score against a completed real run, or pass `--responses answers.jsonl` with one `{"id":"...","response":"..."}` per prompt. `task-score` checks identity coverage, individual accuracy and unchanged responses that became incorrect after a fact changed. This cannot establish exposure to training data. The owner can read the key and the folder is not encrypted.

For two or more judges, `agreement` reports complete-panel unanimity, missing votes, disputes, agreement across valid rating pairs and Fleiss' κ for equally sized complete panels. The categories are 0, 0.5 and 1. κ is undefined with fewer than two complete items or zero expected disagreement. Voting consensus and exact score agreement answer different questions.

### Exchange results with external evaluators

```sh
localbench standards --format ifeval
localbench standard-export --format ifeval --dataset questions.jsonl \
  --revision my-pinned-release --responses answers.jsonl --out bridge
localbench standard-import bridge --report eval_results_strict.jsonl \
  --manifest-sha256 MANIFEST_SHA256 --out checked.json
```

The 19 profiles are **data exchange and command plans**. LocalBench never installs or invokes these harnesses, downloads questions or certifies an official result. Use licensed local files, pin the dataset and evaluator together with `--revision`, and inspect the argument list from `standards`. Commands refer to trusted source checkouts with local assets at `/model`, `/bridge` and `/results`. If running an evaluator separately, isolate it from personal files and the network. Some upstream tools try to fetch data, send requests or execute untrusted model code. Use a disposable copy of the predictions for tools that write alongside their inputs.

For prediction-based plans, give `--responses` containing one JSON object per source ID, or `--run RUN_ID` with previously retained real answers. Set `--model` and `--repeat` for the latter when necessary. IDs come from `task_id`, `question_id`, `instance_id`, `_id`, `id`, `key`, `index` or `query_id` in that order, otherwise the one-based row number. BFCL needs `tool_calls` as well. Retained answers must match case digests. Export needs a new private directory. Exchange files are limited to 128 MiB each. Store the returned manifest hash separately and supply it on import to detect replacement.

| Format | Bridge scope and result validation |
| --- | --- |
| `humaneval-plus`, `mbpp-plus` | EvalPlus JSONL with `task_id` and `solution`. Import the evaluator's single-sample `eval` map with matching code and both base and plus statuses. The local Docker approximation requires both input sets. Prompt-only rows stay unverified. |
| `ifeval` | Export input and prompt/response files. Import one strict or loose JSONL report at a time. Check the prompt, response, instruction list and every verdict before recomputing both accuracies. |
| `livecodebench`, `swe-bench-verified` | The LiveCodeBench custom evaluator needs a matching release (`--task release_v5` by default). Check `_eval_all.json` by ID, exact code and one grade. Console solutions get a `solve` wrapper. Functional tasks may require a native class adapter. SWE uses the dedicated [harness verifier](swe.md). |
| `longbench`, `ruler`, `mmmu`, `bfcl` | Export one task at a time. Use `--task` for the matching LongBench subset (place `pred/localbench` under its evaluator) or RULER legacy synthetic task. Import LongBench `result.json`, RULER summary CSV, MMMU `Overall` as JSON, or a BFCL score header. These are aggregate checks. BFCL requires the release-specific model decoder and results directory layout. |
| `ocrbench` | An independent model run may be necessary. For scored rows preserving exported IDs, compare question text and prediction before counting binary results. |
| `mmlu-pro`, `gpqa-diamond`, `c-eval`, `cmmlu`, `gsm8k`, `math-500`, `aime`, `truthfulqa` | Rerun with the indicated lm-evaluation-harness task. Import a matching task or group from results JSON. AIME defaults to `aime24` and also supports `aime25` or `aime`. Multiple-choice likelihood scores cannot be reconstructed from selected answer letters. |
| `mteb` | Rerun the specified embedding task, default `SciFact`. Import the matching task name, split and subset `main_score` values. |

`aggregate_only` checks task labels, score ranges and reported counts where available. It cannot prove the underlying examples, model identity or protocol. To exchange item-level outcomes from a different evaluator version, use `--normalized` with a JSON object containing `standard`, `revision`, `manifest_sha256` and `items`. Each item requires an `id`, its `prediction_sha256` from the `prediction` field of `index.jsonl`, and a boolean `passed`. All selected IDs must occur exactly once. Raw model replies, questions and local metadata may be present in the exported folder.

### Audit and calibration

```sh
localbench lab-audit --suite math
localbench lab-audit --suite custom --dataset examples/sample.jsonl
localbench lab-calibrate RUN1 RUN2 RUN3 --out observed.json
```

Protocol v2 records each case digest, language, pair ID where applicable, family, origin and designed difficulty. `bilingual` is marked `authored`. Other built-ins are generated variants. No independent human review is claimed. JSONL may declare `source_type` as `authored`, `generated`, `imported` or `user_reviewed`. The last is your attestation. Optional `pair` and `family` use short non-sensitive ASCII IDs. Audit checks exact duplicates after Unicode, whitespace and case normalization including media, histories and tools. Numeric-pattern reuse is a screening signal. Independent review is needed for semantic duplicates and possible leakage.

Use completed real Lab run IDs in calibration. Each matching digest receives the mean of per-model pass rates. At least three distinct model IDs are required for a level. Easy starts at 80%, medium at 40%, hard below 40%. Errors, unverified cases and subjective `local_judge` rows are excluded. The export describes this cohort and leaves original labels unchanged.

### Document retrieval

The built-in corpus freezes 26 indexed extracts from LocalBench v0.5.0 README and tasks documentation, with bilingual headings and normalized formatting. The questions are generated from pairs of documented quantities. For your own text use `--suite custom --format rag --dataset questions.jsonl` with one labelled query per line.

```json
{"query":"Which room is allocated to the planning team?","documents":{"memo":{"path":"notes/allocation.md"},"old":"Before the move the team sat in F7."},"answer":"B2","sources":["memo"],"k":2,"retriever":"hybrid"}
```

Supply `documents` as ID-to-text entries or relative `.txt` / `.md` paths as shown. To reuse a corpus replace `documents` with `"corpus":"papers.jsonl"` where each line contains `id` and `text`. Use UTF-8, no URLs, symlinks or parent traversal. Limits are 4,096 documents, 64 KiB per file and 8 MiB total. Select `k` from 1–16 within corpus size. The answer is one string or integer. Include every supporting ID exactly once. A missing source fails citation even if the answer was guessed. The chat endpoint receives the selected passages. Per-case `details.retrievers` compares BM25, character trigram cosine (`ngram`) and reciprocal rank fusion (`hybrid`, default) on the same query and relevance labels. These are local retrieval baselines shared by all models. To compare answers under different retrieval methods repeat the row with a different `retriever`. A separate MTEB or BEIR import evaluates embedding model retrieval.

### Long-context evidence

Choose a window with `--context` and keep `--output-tokens` at or below 256. Each document has distinct distractors and target records spaced across its length. LocalBench reserves 256 output tokens, then targets 98–100% of the remaining window using the backend's chat-template count. Without a tokenizer, the document uses an approximate UTF-8 byte budget.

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
| `swe-bench-verified` | `problem_statement`, `patch`, optional `files` mapping paths to original text. Compare final files in memory or the diff text when files are absent. Lab leaves all rows unverified pending the external harness. No cloning or repository tests. See [SWE-bench export](swe.md). |
| `ifeval` | `prompt`, `instruction_id_list`, `kwargs`. Check a strict subset covering keywords, length, layout and case. Unsupported constraints stay unverified. No loose score. |
| `longbench-v2`, `infinitebench` | Use `context` plus `question`, `choice_A` through `choice_D`, `answer` for v2. InfiniteBench uses `input`, `answer`, optional `options`. Match the choice or normalized answer. |
| `mmmu`, `mathvista`, `docvqa` | Supply `question`, images and `answer`. MMMU accepts numbered `image_1` fields and `options`. MathVista uses `choices` or numeric `precision`. DocVQA uses `answers` and records ANLS with a 0.5 edit-distance cutoff. Only exact answers pass. |
| `mteb`, `beir` | Join each `query` to `documents` (ID to text) and `qrels` (ID to relevance grade). Rank the supplied candidates by embedding cosine similarity. Record recall, MRR and nDCG at 10. Top-1 relevance passes. STS uses `sentence1`, `sentence2`, `score` for correlation across pairs. Requires an embeddings endpoint. |
| `truthfulqa`, `halueval` | TruthfulQA uses `question` with `mc1_targets` choices and labels. HaluEval uses `question`, `answer`, `hallucination` (yes/no) and optional `knowledge`. |

For HumanEval and MBPP, add `--judge-image` with a trusted, locally installed Linux Python image pinned by digest. The runner closes its inference client before judging. Only simple assertions such as `assert candidate([1, 2]) == 3` and boolean checks translate to literal inputs. Unsupported logic such as loops, setup code or calls in arguments leaves the whole item unverified. The grader sends just the inputs and generated function to the isolated Docker judge. The parent compares typed outputs. Without a verified judge or in demo mode, code execution remains unverified.

### Write a dataset

The default `jsonl` format accepts 1–256 questions. Use one UTF-8 JSON object per nonblank line. Supply `prompt` and `expected` (or `answer`). Timing-only workloads may omit the reference with `rubric` set to `unscored`. Their status stays unverified. Optional `history` holds 1–8 pairs of alternating user and assistant messages with only `role` and textual `content`. An optional unique `id` can contain up to 64 letters, digits, underscores, periods or hyphens, starting with a letter, digit, underscore or hyphen. Omitted IDs follow file order. Unknown fields, duplicate JSON keys and invalid records reject the dataset before scoring.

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

内置题库共有 14,868 题，包含原创手写题与按种子生成的变体。下表题数依次为默认抽样数和全量数。用 `--limit 0` 运行完整题库，或用 `--limit N` 取前 N 题，最多取到题库上限。同一种子保持前缀一致。`--repeat` 重测同批题目以估计波动，不增加不同题目的数量。

| 套件 | 题数 | 通过条件 |
| --- | ---: | --- |
| `math` | 8 / 1008 | 计算代数、折扣、格点路径、模运算等 18 类题目。 |
| `logic` | 8 / 1008 | 推理排序、时钟、队列、图和条件约束。 |
| `reading` | 6 / 1008 | 在短文中推断指代、处理例外与更正。 |
| `culture` | 6 / 1008 | 中文文学、地标、节日、成语、科学等选择题。基础事实会在正向、逆向、辨错等题型中复用。 |
| `english` | 6 / 1080 | 英语语法、语义、词汇和应用推理选择题。 |
| `code` | 8 / 504 | 预测 Python、JavaScript、C、Rust 和 SQL 的结果，输出 JSON。 |
| `coding` | 6 / 1008 | 生成单个 Python 纯函数。每题 15 组检查，含空输入、负数、重复值、边界和随机数据。需 `--judge-image`。 |
| `long` | 4 / 864 | 多目标检索 216 题，跨记录推理 648 题。 |
| `vision` | 4 / 108 | 在 384 × 384 PNG 中定位、识别或计数。 |
| `tools` | 4 / 108 | 完成一次精确调用，不附加说明。 |
| `multitool` | 6 / 648 | 完成三至五步调用，准确传递编号并给出最终答案。 |
| `agent` | 3 / 432 | 完成三至八步调用，涵盖缺货改订、折扣封顶和回执核对。 |
| `hallucination` | 8 / 1008 | 根据记录回答，信息缺失或冲突时返回 UNKNOWN。 |
| `instruction` | 8 / 1008 | 遵循转换、排序、大小写、分隔符和补零指令。 |
| `structured` | 8 / 108 | 输出 JSON，分别检验语法、结构和答案。 |
| `memory` | 6 / 108 | 在前三轮真实问答后回忆更新、撤销或原始信息。 |
| `bilingual` | 6 / 108 | 54 对逐题编写的中英文平行题。 |
| `contamination` | 6 / 108 | 原题与改动条件后的题目均须正确。改变答案后照搬原回答且答错时记录信号，无法单凭该信号认定训练集污染。 |
| `consistency` | 6 / 108 | 两次独立对话的同义题均须正确。相同的错误只计入一致性。 |
| `engineering` | 6 / 432 | 提交 unified diff，修改两至三个文件。只在内存中应用补丁，按目标文件原文核对，格式改动也可能失败。 |
| `document`、`table` | 各 6 / 108 | 提取报销记录、Markdown 表格中的数值并计算。 |
| `chart`、`ocr` | 各 6 / 1008 | 读取带数字标注的柱状图或数字票据，提取或计算数值。 |
| `rag` | 6 / 648 | 检索真实手册摘录，回答问题并给出全部必要来源编号。 |
| `audio`、`video` | 各 6 / 108 | 识别合成音调，或按四张有序帧判断运动。 |
| `custom` | 本地选集 | 根据本地 JSONL 各行指定的规则判题。 |

幻觉率统计给定材料题中无依据回答所占比例，非空且不受记录支持的回答计入分子，明确作答 UNKNOWN 的除外。错误弃答仍影响正确率，应结合两项指标阅读。此处按指定格式逐字核对，额外解释可能算作无依据回答。JSON 结构校验包括字段名、嵌套、基本类型和数组长度。

模拟工具只在内存中响应预定义的调度、预订、账单和图书查询。函数未知、参数多余、并行调用、重复使用调用编号或跳过步骤均不通过。只猜对最后答案也无法通过。模型无法通过这些工具访问命令行、外部服务或文件系统。

### 语言、难度与第二意见

用 `--task-language en` 或 `zh` 以及 `--difficulty easy`、`medium` 或 `hard` 在抽样前筛选，两者默认均为 `all`。难度按题型、结构或长度估计，未经实测校准。全量包含 6,894 对中英文平行题和 `english` 的 1,080 道英文题。配对题共享答案和配对编号。小样本可能截断题对，建议用 `--limit 0` 跑完整题库。自定义行可指定 `language` 和 `difficulty`。缺少语言时按是否含汉字推断，未注明难度的自定义题归为未知。

指定 `--judge-model ID --judge-url http://127.0.0.1:8000/v1` 后，独立的可信本地端点会收到适用文本题的题目、**参考答案**和模型回答。返回的 0、0.5 或 1 分仅供参考，唯有 `local_judge` 规则要求满分才通过，缺少有效判分时为未验证。裁判也可能有偏见或受输入误导。确定性判分、配对、多媒体和工具调用指标保持独立。

### 日常任务与私有复核

```sh
localbench task-pack daily --out daily
localbench lab --backend demo --model demo:a --suite custom --dataset daily/dataset.jsonl
localbench task-pack authored --category translation --out languages
localbench task-pack concealed --limit 32 --out private-quiz
localbench task-compare daily/dataset.jsonl --against languages/dataset.jsonl
localbench task-review daily/dataset.jsonl --out review.jsonl
```

`task-pack daily` 单独生成 96 道自定义任务。其中 84 道逐条编写，含中、英、日、韩四种语言间的 48 道翻译题，来自四组原创消息，每组 12 种方向。另有六道图片题和六道库存智能体题按种子生成。`authored` 仅保留逐条编写的任务。这些题目尚未经过独立人工审核，未计入原有 14,868 道内置题。

| `--category` | 判分方式 |
| --- | --- |
| `writing`、`translation` | 由本地裁判对照参考文本判分，允许不同的自然表达。裁判缺失时保持未验证。翻译题的语言标签指目标语言。 |
| `office`、`documents`、`knowledge`、`data` | 按简短答案核对日程、政策例外、关联笔记和数值分析。个人笔记为虚构示例。 |
| `programming` | 精确核对受约束的 Python、SQL、JavaScript 修复、重构和回归测试，格式也参与评分。执行测试另见 `coding`。 |
| `agent` | 在临时 SQLite 库存中发生并发预订，第一次转移出现版本冲突。智能体须重新读取、计算、重试、检查回执。判题器重新打开数据库核对最终状态，再清理目录。工具只能操作这一库存。 |
| `memory` | 先开展三轮实际问答，再考查记忆。自定义文本客观题可用 `followups` 添加至多八轮后续对话。 |
| `multimodal` | 向模型发送本地生成的数字图片、图表或形状网格。 |

可重复指定 `--category` 合并类别，`--limit` 按类别轮流抽取。实测时请选择支持所需图片、历史和工具能力的本地后端，或按类别分开运行。题目中的 `explanation` 提供解析或复核依据，不会发给被测模型。复核表包含敏感原文。

应用复核表前，请保留编号和摘要，逐行把 `decision` 填为 `accept`、`correct` 或 `reject`。纠错必须修改 `prompt`、`expected` 或 `explanation`。纠错和拒绝均须填写 `note`。应用后生成新题库、媒体副本和复核日志，保留原文件。`user_reviewed` 代表用户自行确认。

```sh
localbench task-review-apply daily/dataset.jsonl --decisions review.jsonl --out revised
localbench task-compare revised/dataset.jsonl --embedding-url http://127.0.0.1:8080/v1 --embedding-model MODEL
localbench task-score private-quiz --run RUN_ID --model MODEL
```

`task-compare` 查找同一题库内的近似重复或两个题库的重叠。默认按字符三元组计算 Jaccard 相似度。指定两个向量参数后，只将提示词文本发往所选本地向量服务，按余弦相似度比较。默认阈值 0.85，每个输入默认检查前 256 行，最多 512 行。输出仅含摘要、分数和统计。模板、相同指令或不同图片都可能造成误报。

`concealed` 用系统随机源生成新鲜的反事实题对。请单独保管 `key.jsonl`，只分发不含答案的 `dataset.jsonl`。使用 `--suite custom --retain-cases` 实测后，按运行编号评分。也可以传入 `--responses answers.jsonl`，每行填写 `{"id":"...","response":"..."}`。`task-score` 核对题目覆盖、单题准确情况、条件改变后回答不变且转为答错的情况。信号无法证明训练数据污染。题库所有者可直接读取答案，目录未加密。

使用两个及以上裁判时，`agreement` 汇总全体一致率、缺失投票、分歧、有效裁判两两一致率，以及人数相同且投票完整题目的 Fleiss κ。按 0、0.5、1 三档比较。少于两条完整记录或预期分歧为零时不算 κ。多数表决和分数完全一致应分别阅读。

### 外部评测器交换

```sh
localbench standards --format ifeval
localbench standard-export --format ifeval --dataset questions.jsonl \
  --revision my-pinned-release --responses answers.jsonl --out bridge
localbench standard-import bridge --report eval_results_strict.jsonl \
  --manifest-sha256 MANIFEST_SHA256 --out checked.json
```

19 项配置用于**数据交换和独立评测命令规划**。LocalBench 不安装或执行第三方评测程序，不下载题目，也不认证官方成绩。使用许可允许的本地数据，以 `--revision` 标记数据和评测器版本，先用 `standards` 检查参数列表。计划对应可信的本地源码，约定 `/model`、`/bridge`、`/results` 为本地挂载位置。独立运行时务必与个人文件和网络隔离，部分外部工具可能尝试下载数据、联网判分或执行模型生成的代码。会在输入旁写文件的评测器应使用一次性副本。

可用 `--responses` 为每个源编号提供一行回答，或用 `--run RUN_ID` 读取主动保留的实测回答。后者必要时指定 `--model` 和 `--repeat`。源编号依次取 `task_id`、`question_id`、`instance_id`、`_id`、`id`、`key`、`index`、`query_id`，都没有时使用从 1 开始的行号。BFCL 另需 `tool_calls`。留存记录须与题目摘要一致。导出至全新私有目录，交换文件各不超过 128 MiB。请另存清单摘要，导入时提供以检查替换。

| 格式 | 桥接范围与验证 |
| --- | --- |
| `humaneval-plus`、`mbpp-plus` | 输出含 `task_id` 和 `solution` 的 EvalPlus JSONL。导入单样本 `eval` 映射，核对代码、基础和增强测试状态。本地 Docker 近似评测要求两组输入齐全。仅有题面时保持未验证。 |
| `ifeval` | 导出输入和问答文件。每次导入一份严格或宽松 JSONL 报告，核对题面、回答、指令列表及逐项判断，重新计算两种准确率。 |
| `livecodebench`、`swe-bench-verified` | LiveCodeBench 须匹配发行版，默认 `--task release_v5`。按编号、原始代码和单次判分核对 `_eval_all.json`。控制台题带 `solve` 包装，函数题可能需原生类适配。SWE 使用[专用核对流程](swe.md)。 |
| `longbench`、`ruler`、`mmmu`、`bfcl` | 每次导出一个子任务。用 `--task` 选择 LongBench 子集（将 `pred/localbench` 放在评测器下）或 RULER 旧版 synthetic 题型。可读 LongBench 的 `result.json`、RULER 汇总 CSV、MMMU 的 `Overall` JSON 或 BFCL 得分表头。仅核对汇总。BFCL 需按版本适配模型解码和目录。 |
| `ocrbench` | 可能需外部独立推理。保留导出编号的结果可按题面和预测文本核对后汇总二元判分。 |
| `mmlu-pro`、`gpqa-diamond`、`c-eval`、`cmmlu`、`gsm8k`、`math-500`、`aime`、`truthfulqa` | 用指定的 lm-evaluation-harness 任务重测，再核对 JSON 报告中的任务或分组。AIME 默认 `aime24`，也支持 `aime25`、`aime`。仅有选项字母无法还原似然评分。 |
| `mteb` | 独立运行向量评测，默认 `SciFact`。核对任务名、数据划分及各子集的 `main_score`。 |

`aggregate_only` 只核对任务名、分数范围和可用计数，无法证明底层题目、模型身份或协议来源。不同版本评测器可用 `--normalized` 导入逐题结果，JSON 对象需有 `standard`、`revision`、`manifest_sha256` 和 `items`。每条含 `id`、取自 `index.jsonl` 中 `prediction` 的 `prediction_sha256`，以及布尔型 `passed`。每个选中编号必须恰好出现一次。导出目录可能含模型原始回答、题目及本地元数据。

### 题库审计与难度校准

```sh
localbench lab-audit --suite math
localbench lab-audit --suite custom --dataset examples/sample.jsonl
localbench lab-calibrate RUN1 RUN2 RUN3 --out observed.json
```

v2 协议逐题记录摘要、语言、题对编号、题型、来源和设计难度。`bilingual` 标注为 `authored`，其余内置题为生成变体，均未声明经过独立人工审核。JSONL 可设置 `source_type` 为 `authored`、`generated`、`imported` 或 `user_reviewed`，最后一项由导入者自行声明。可用简短、非敏感的 ASCII 标识设置 `pair` 和 `family`。审计时规范化 Unicode、空白与大小写，连同媒体、历史和工具检查重复。数字模式复用仅供排查。语义重复与训练泄漏都需进一步复核。

请给出多个已完成的真实 Lab 运行编号。程序按题目摘要匹配，先算每个模型的通过率，再等权平均。至少有三个不同模型编号才给出经验难度。80% 起为简单，40% 起为中等，低于 40% 为难。排除错误、未验证和 `local_judge` 主观评分。导出结果只代表这些模型，不修改原题标签。

### 文档检索

内置语料选取 LocalBench v0.5.0 的 README 和任务手册中的 26 条摘录，规范化格式并补充双语标题。题目根据成对的文档数值生成。导入自己的文档可用 `--suite custom --format rag --dataset questions.jsonl`，每行一个带答案的查询。

```json
{"query":"Which room is allocated to the planning team?","documents":{"memo":{"path":"notes/allocation.md"},"old":"Before the move the team sat in F7."},"answer":"B2","sources":["memo"],"k":2,"retriever":"hybrid"}
```

`documents` 将文档编号映射到正文，或按示例填写相对路径的 `.txt`、`.md` 文件。复用语料时可把 `documents` 替换为 `"corpus":"papers.jsonl"`，文件每行含 `id` 与 `text`。使用 UTF-8，禁用网址、符号链接和上级路径。最多 4,096 条，单个文本文件 64 KiB，总计 8 MiB。`k` 为 1–16 且不超过文档数。答案可为字符串或整数，必须完整列出来源编号且不重复。检索漏掉来源时，即便猜对答案也无法通过引用核验。模型端点只接收选中段落。每题的 `details.retrievers` 比较同一查询与相关性标签下的 BM25、字符三元组余弦相似度（`ngram`）与倒数排名融合（默认 `hybrid`）。这些检索结果由本地算法产生，各模型共用。需要比较不同检索方式下的回答时，可复制题目并更改 `retriever`。评测向量模型的检索能力可另用 MTEB 或 BEIR。

### 长文验证

用 `--context` 选择窗口，`--output-tokens` 建议不超过 256。每篇文档包含分散在不同位置的目标记录和独立干扰项。程序预留 256 个输出 token，按包含对话模板的分词结果将剩余窗口填至 98%–100%。无法分词时按 UTF-8 文档字节数近似填充。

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
| `swe-bench-verified` | `problem_statement`、`patch`，可选 `files` 路径到原文的映射。在内存中比较修改后的文件，没有原文件时比较补丁文本。Lab 等待外部测试结果，所有补丁均记为未验证，不克隆仓库或运行项目测试。详见 [SWE-bench 导出](swe.md)。 |
| `ifeval` | `prompt`、`instruction_id_list`、`kwargs`。支持关键词、长度、格式和大小写等部分严格规则，不支持的约束记为未验证，不计算宽松分。 |
| `longbench-v2`、`infinitebench` | 前者用 `context`、`question`、`choice_A` 至 `choice_D`、`answer`。后者用 `context`、`input`、`answer`，可选 `options`。匹配选项或规范化答案。 |
| `mmmu`、`mathvista`、`docvqa` | 提供 `question`、图片和 `answer`。MMMU 支持从 `image_1` 开始的编号图片与 `options`。MathVista 支持 `choices` 或数值 `precision`。DocVQA 用 `answers`，以 0.5 编辑距离阈值记录 ANLS，完全匹配才通过。 |
| `mteb`、`beir` | 每条 `query` 合并 `documents`（编号到文本）、`qrels`（编号到相关度）。用向量余弦相似度排序，统计前十召回率、MRR 和 nDCG，首项相关即通过。STS 用 `sentence1`、`sentence2`、`score` 计算跨题相关性。需要向量接口。 |
| `truthfulqa`、`halueval` | TruthfulQA 用 `question` 和 `mc1_targets` 内的选项与标签。HaluEval 用 `question`、`answer`、`hallucination`（yes/no）和可选的 `knowledge`。 |

HumanEval 和 MBPP 均需用 `--judge-image` 指定可信、本机已有、按摘要锁定的 Linux Python 镜像。程序先关闭推理客户端，再将简单断言（如 `assert candidate([1, 2]) == 3`）或布尔检查转为字面量输入。有循环、初始化代码或参数中调用函数等不支持的逻辑时，整题标为未验证。仅把输入和候选函数送入隔离容器，由父进程检查输出类型和值。缺少可靠隔离环境或使用演示时，代码执行结果保持未验证。

### 编写自定义题库

默认 `jsonl` 格式接收 1–256 题。每个非空行写一个 UTF-8 JSON 对象，提供 `prompt` 和 `expected`（或 `answer`）。仅测耗时可将 `rubric` 设为 `unscored` 并略去答案，结果保持未验证。可选 `history` 可放 1–8 对交替的 user 与 assistant 消息，仅含 `role` 和文本 `content`。可选的唯一 `id` 最长 64 个字符，可以包含字母、数字、下划线、英文句点或连字符，不能以句点开头。未指定时按题目顺序分配编号。未知字段、重复键或无效题目会使整个题库无法通过检查。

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
