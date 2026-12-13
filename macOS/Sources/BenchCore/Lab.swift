import Foundation

public enum LabBackend: String, CaseIterable, Identifiable, Codable {
    case demo, mlx, ollama, gguf, lmstudio, llamaCpp = "llama.cpp", omlx, openai
    case ollamaAPI = "ollama-api"

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .demo: return tr("合成回放", "Synthetic replay")
        case .mlx: return "MLX-LM"
        case .ollama: return tr("受管 Ollama", "Managed Ollama")
        case .gguf: return tr("本地 GGUF", "Local GGUF")
        case .lmstudio: return "LM Studio"
        case .llamaCpp: return "llama.cpp"
        case .omlx: return "oMLX"
        case .openai: return tr("OpenAI 兼容服务", "OpenAI-compatible API")
        case .ollamaAPI: return "Ollama API"
        }
    }

    public var endpoint: String? {
        switch self {
        case .lmstudio: return "http://127.0.0.1:1234/v1"
        case .llamaCpp: return "http://127.0.0.1:8080/v1"
        case .omlx, .openai: return "http://127.0.0.1:8000/v1"
        case .ollamaAPI: return "http://127.0.0.1:11434/v1"
        default: return nil
        }
    }

    public func supports(_ suite: LabSuite) -> Bool {
        switch suite {
        case .vision, .embedding, .reranker, .resident, .chart, .audio, .video, .ocr: return self == .demo || endpoint != nil
        case .startup: return endpoint == nil
        case .agent, .tools, .stress, .mixed, .memory, .prefix, .conversation, .multitool: return self == .demo || self == .gguf || endpoint != nil
        default: return true
        }
    }
}

public enum LabSuite: String, CaseIterable, Identifiable, Codable {
    case prefix, conversation, reading, culture, english, ocr, coding, multitool
    case performance, math, logic, code, long, vision, tools, agent, custom, stress
    case prefill, decode, mixed, resident, bilingual, contamination, consistency, engineering, document, table, chart, rag, audio, video
    case hallucination, instruction, structured, memory, startup, soak, embedding, reranker
    public var id: String { rawValue }
    public var title: String {
        switch self {
        case .prefill: return tr("预填充", "Prefill")
        case .decode: return tr("解码", "Decoding")
        case .mixed: return tr("混合负载", "Mixed load")
        case .resident: return tr("多模型驻留", "Model residency")
        case .bilingual: return tr("中英双语", "Bilingual")
        case .contamination: return tr("污染检测", "Contamination")
        case .consistency: return tr("回答一致性", "Consistency")
        case .engineering: return tr("工程任务", "Engineering")
        case .document: return tr("文档理解", "Documents")
        case .table: return tr("表格推理", "Tables")
        case .chart: return tr("图表理解", "Charts")
        case .rag: return tr("检索增强", "RAG")
        case .audio: return tr("音频理解", "Audio")
        case .video: return tr("视频理解", "Video")
        case .conversation: return tr("多轮性能", "Conversation timing")
        case .prefix: return tr("前缀复用", "Prefix reuse")
        case .reading: return tr("阅读理解", "Reading")
        case .culture: return tr("文化常识", "Culture")
        case .english: return tr("英语", "English")
        case .ocr: return tr("文字识别", "OCR")
        case .coding: return tr("生成代码", "Code generation")
        case .multitool: return tr("多工具任务", "Tool chains")
        case .performance: return tr("推理性能", "Inference")
        case .math: return tr("数学", "Math")
        case .logic: return tr("逻辑推理", "Logic")
        case .code: return tr("编程", "Coding")
        case .long: return tr("长文检索", "Long context")
        case .vision: return tr("视觉理解", "Vision")
        case .tools: return tr("工具调用", "Tool use")
        case .agent: return tr("多步任务", "Agent")
        case .custom: return tr("自定义题集", "Custom dataset")
        case .stress: return tr("并发压力", "Concurrency")
        case .hallucination: return tr("幻觉检测", "Hallucination")
        case .instruction: return tr("指令遵循", "Instructions")
        case .structured: return tr("结构化输出", "Structured output")
        case .memory: return tr("多轮记忆", "Chat memory")
        case .startup: return tr("启动延迟", "Startup")
        case .soak: return tr("持续运行", "Endurance")
        case .embedding: return tr("向量检索", "Embeddings")
        case .reranker: return tr("重排序", "Reranking")
        }
    }
}

public struct LabDraft: Equatable, Codable {
    public private(set) var backend = LabBackend.demo
    public var models = ["demo:a", "demo:b"]
    public var endpoint = ""
    public var suites: Set<LabSuite> = [.performance, .math, .logic]
    public var dataset = ""
    public var sweep = false
    public var repeats = 3
    public var context = 8192
    public var inputTokens = 512
    public var outputTokens = 128
    public var concurrency = 4
    public var warmup = 1
    public var timeout = 120
    public var seed = 42
    public var experiments = LabExperiments()
    // Optional storage preserves preset decoding for the existing v0.4 library.
    private var storedAdvanced: LabExtensions?
    public var advanced: LabExtensions {
        get { storedAdvanced ?? LabExtensions() }
        set { storedAdvanced = newValue }
    }
    private var storedTuning: LabTuning?
    public var tuning: LabTuning {
        get { storedTuning ?? LabTuning() }
        set { storedTuning = newValue }
    }
    public var concurrent: Bool { suites.contains(.stress) || suites.contains(.mixed) }
    public var previewArguments: [String] { ["lab-preview"] + Array(arguments.dropFirst()) }


    public init() {}

    public mutating func choose(_ value: LabBackend) {
        guard value != backend else { return }
        backend = value
        advanced.priorities = [:]
        advanced.powerPair = ""
        endpoint = value.endpoint ?? ""
        models = value == .demo ? ["demo:a", "demo:b"] : []
        suites = suites.filter { value.supports($0) }
        if suites.isEmpty { suites = [.performance] }
        sweep = false
        experiments.peers = []
        experiments.autoRuntime = false
        experiments.draft = ""
        experiments.kvTypes = []
        if value == .mlx || value == .ollama { tuning.batches = "" }
    }

    public mutating func add(_ name: String) {
        let value = name.trimmingCharacters(in: .whitespacesAndNewlines)
        if !value.isEmpty && !models.contains(value) { models.append(value); models = orderedModels }
    }

    public var endpointError: String? {
        guard backend.endpoint != nil else { return nil }
        guard let parts = URLComponents(string: endpoint),
              parts.scheme == "http" || parts.scheme == "https",
              let host = parts.host?.lowercased(), parts.port != 0,
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil
        else { return tr("服务地址须为本机 HTTP(S) 回环地址，不能包含密钥。", "Use a local HTTP(S) loopback URL without credentials.") }
        let pieces = host.components(separatedBy: ".")
        let ipv4 = pieces.count == 4 && pieces.first == "127" && pieces.allSatisfy { UInt8($0) != nil }
        if !ipv4 && !["localhost", "[::1]", "::1"].contains(host) {
            return tr("只允许本机回环地址。", "Only loopback URLs are allowed.")
        }
        return nil
    }

    public var issue: String? {
        if let error = advanced.issue(for: self) { return error }
        if let error = tuning.issue(for: self) { return error }
        if let error = endpointError { return error }
        if let error = experiments.issue(for: self) { return error }
        if models.isEmpty { return tr("请先添加一个本地模型。", "Add a local model first.") }
        if models.count > 64 { return tr("一次最多选择 64 个模型。", "Select up to 64 models per run.") }
        if (backend == .mlx || backend == .gguf) && !models.allSatisfy({ $0.hasPrefix("/") }) {
            return tr("请使用文件选择器或填写绝对路径。", "Use the file picker or enter an absolute path.")
        }
        if suites.isEmpty { return tr("至少选择一套评测。", "Select at least one suite.") }
        if suites.contains(.custom) && dataset.isEmpty { return tr("请选择本地题集。", "Select a local dataset.") }
        if suites.contains(where: { !backend.supports($0) }) { return tr("当前入口不支持所选评测。", "The selected backend does not support this suite.") }
        if !(1024...131072).contains(context) { return tr("上下文范围为 1024 至 131072。", "Context must be between 1024 and 131072.") }
        if !(1...65536).contains(inputTokens) || !(1...8192).contains(outputTokens) {
            return tr("输入须为 1 至 65536，输出须为 1 至 8192。", "Input must be 1–65536 and output 1–8192.")
        }
        let windows = experiments.contexts.components(separatedBy: ",").compactMap {
            Int($0.trimmingCharacters(in: .whitespaces))
        }
        let shortest = windows.min() ?? context
        let target = windows.isEmpty ? inputTokens : 32
        let prompt = suites == [.decode] ? min(target, 128) : target
        let output = suites == [.prefill] ? 1 : outputTokens
        let speedSuite = !suites.isDisjoint(with: [.performance, .stress, .startup, .soak, .mixed, .prefill, .decode, .resident])
        if suites.contains(.conversation) && min(256, target) + output * 2 + 64 > shortest {
            return tr("请为两轮对话预留足够的上下文。", "Allow enough context for both turns.")
        }
        if output >= shortest || (speedSuite && prompt + output > shortest) {
            return tr("请扩大上下文或减少输入与输出。", "Increase the context or reduce input and output.")
        }
        if suites.contains(.long) && outputTokens > 256 { return tr("长文评测的输出上限为 256 token。", "Long-context output is limited to 256 tokens.") }
        if !(1...86400).contains(timeout) { return tr("超时范围为 1 至 86400 秒。", "Timeout must be 1–86400 seconds.") }
        if !(1...100).contains(repeats) || !(0...5).contains(warmup) { return tr("重复或预热次数超出范围。", "Repetitions or warmups are outside the allowed range.") }
        if !(1...16).contains(concurrency) { return tr("并发数范围为 1 至 16。", "Concurrency must be between 1 and 16.") }
        if !(0...2_147_483_647).contains(seed) { return tr("种子范围为 0 至 2147483647。", "Seed must be between 0 and 2147483647.") }
        return nil
    }

    private var service: [String] {
        ["--backend", backend.rawValue] + (backend.endpoint == nil ? [] : ["--url", endpoint])
    }

    public var discovery: [String] { ["lab-models"] + service }

    public var arguments: [String] {
        var args = ["lab"] + service
        for model in orderedModels { args += ["--model", model] }
        for suite in LabSuite.allCases where suites.contains(suite) {
            args += ["--suite", suite.rawValue]
        }
        args += ["--repeat", String(repeats), "--context", String(context),
                 "--input-tokens", String(inputTokens), "--output-tokens", String(outputTokens),
                 "--warmup", String(warmup), "--seed", String(seed),
                 "--concurrency", concurrent ? String(concurrency) : "1"]
        if timeout != 120 { args += ["--timeout", String(timeout)] }
        if suites.contains(.custom) { args += ["--dataset", dataset] }
        if sweep { args.append("--quant-sweep") }
        args += experiments.arguments(for: self)
        args += tuning.arguments(for: self)
        return args + advanced.arguments(for: self)
    }
}

public struct LabHistory: Decodable, Identifiable {
    public let resumable, archived: Bool?
    public let run, created, backend, status: String
    public let synthetic: Bool
    public let models, suites: [String]
    public var id: String { run }
}

public struct LabStat: Decodable {
    public let mean, low, high, median, p95: Double?
    public let n: Int
}

public struct LabComparison: Decodable {
    public struct Delta: Decodable {
        public let difference, percent: Double?
    }
    public let baseline: String
    public let identicalWorkload: Bool
    public let metrics: [String: Delta]
}

public struct LabLatency: Decodable {
    public let p90, p99, p999: Double?
    public let p50, p95: Double
    public let n: Int
}

public struct LabSample: Decodable {
    public struct Call: Decodable {
        public let generationTps: Double?
        public let promptTokens, completionTokens, cacheHits: Double?
        public let generationSource: String?
    }
    public let id, status, reason: String?
    public let `repeat`: Int?
    public let calls: [Call]?
}

public struct LabEndurance: Decodable {
    public let hours, requests: Int
    public let verified: Bool
    public let reasons: [String]
}

public struct LabPowerPair: Decodable {
    public let matched: Int
    public let run: String
}

public struct LabRow: Decodable {
    public let endurance: LabEndurance?
    public let powerComparison: [String: Double]?
    public let paused: Bool?
    public let telemetry: LabTelemetrySummary?
    public let swePredictions: SWEArtifact?
    public let variant: LabVariant?
    public let timeline: [LabSoakPoint]?
    public let workload: String?
    public let model, suite, status: String
    public let passed, judged, count, errors: Int
    public let reason: String?
    public let latencyS: LabLatency?
    public let ttftS: LabPercentiles?
    public let comparison: LabComparison?
    public let unverified: Int?
    public let samples: [LabSample]?
    public let metrics: [String: LabStat]

    public var generationSources: Set<String> {
        var result = Set<String>()
        for sample in samples ?? [] where sample.status != "error" {
            for call in sample.calls ?? [] where call.generationTps != nil {
                result.insert(call.generationSource ?? "unknown")
            }
        }
        return result
    }
}

public struct LabSettings: Decodable {
    public let kvTypes, batches, taskLanguage, difficulty: String?
    public let temperature, topP: Double?
    public let topK: Int?
    public let think: Bool?
    public let contexts, concurrencies, format: String?
    public let limit, duration: Int?
    public let speculative: Bool?
    public let context, inputTokens, outputTokens, seed, concurrency, timeout, warmup: Int?
    public let `repeat`: Int?
}

public struct LabReport: Decodable {
    public let powerPair: LabPowerPair?
    public let device: Device?
    public let csv: String?
    public let telemetry: LabTelemetrySummary?
    public let curves: [LabSweepCurve]?
    public let run, created, backend, status: String
    public let reason, version: String?
    public let settings: LabSettings?
    public let quantSweep: Bool?
    public let synthetic: Bool
    public let rows: [LabRow]
    public let html, json: String?
    public var suites: [String] { Array(Set(rows.map(\.suite))).sorted() }

    public static func read(_ url: URL) throws -> LabReport {
        let data = try Data(contentsOf: url, options: .mappedIfSafe)
        return try decode(LabReport.self, from: data)
    }
}
