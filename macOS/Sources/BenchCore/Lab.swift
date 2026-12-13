import Foundation

public enum LabBackend: String, CaseIterable, Identifiable {
    case demo, mlx, ollama, gguf, lmstudio, llamaCpp = "llama.cpp", omlx, openai
    case ollamaAPI = "ollama-api"

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .demo: return "合成回放"
        case .mlx: return "MLX-LM"
        case .ollama: return "受管 Ollama"
        case .gguf: return "本地 GGUF"
        case .lmstudio: return "LM Studio"
        case .llamaCpp: return "llama.cpp"
        case .omlx: return "oMLX"
        case .openai: return "OpenAI 兼容服务"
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
        case .vision: return self == .demo || endpoint != nil
        case .agent, .tools, .stress: return self == .demo || self == .gguf || endpoint != nil
        default: return true
        }
    }
}

public enum LabSuite: String, CaseIterable, Identifiable {
    case performance, math, logic, code, long, vision, tools, agent, custom, stress
    public var id: String { rawValue }
    public var title: String {
        switch self {
        case .performance: return "推理性能"
        case .math: return "数学"
        case .logic: return "逻辑推理"
        case .code: return "编程"
        case .long: return "长文检索"
        case .vision: return "视觉理解"
        case .tools: return "工具调用"
        case .agent: return "多步任务"
        case .custom: return "自定义题集"
        case .stress: return "并发压力"
        }
    }
}

public struct LabDraft: Equatable {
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

    public init() {}

    public mutating func choose(_ value: LabBackend) {
        guard value != backend else { return }
        backend = value
        endpoint = value.endpoint ?? ""
        models = value == .demo ? ["demo:a", "demo:b"] : []
        suites = suites.filter { value.supports($0) }
        if suites.isEmpty { suites = [.performance] }
        sweep = false
    }

    public mutating func add(_ name: String) {
        let value = name.trimmingCharacters(in: .whitespacesAndNewlines)
        if !value.isEmpty && !models.contains(value) { models.append(value) }
    }

    public var endpointError: String? {
        guard backend.endpoint != nil else { return nil }
        guard let parts = URLComponents(string: endpoint),
              parts.scheme == "http" || parts.scheme == "https",
              let host = parts.host?.lowercased(), parts.port != 0,
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil
        else { return "服务地址须为本机 HTTP(S) 回环地址，不能包含密钥。" }
        let pieces = host.components(separatedBy: ".")
        let ipv4 = pieces.count == 4 && pieces.first == "127" && pieces.allSatisfy { UInt8($0) != nil }
        if !ipv4 && !["localhost", "[::1]", "::1"].contains(host) {
            return "只允许本机回环地址。"
        }
        return nil
    }

    public var issue: String? {
        if let error = endpointError { return error }
        if models.isEmpty { return "请先添加一个本地模型。" }
        if models.count > 64 { return "一次最多选择 64 个模型。" }
        if (backend == .mlx || backend == .gguf) && !models.allSatisfy({ $0.hasPrefix("/") }) {
            return "请使用文件选择器或填写绝对路径。"
        }
        if suites.isEmpty { return "至少选择一套评测。" }
        if suites.contains(.custom) && dataset.isEmpty { return "请选择 JSONL 题集。" }
        if suites.contains(where: { !backend.supports($0) }) { return "当前入口不支持所选评测。" }
        if !(1024...131072).contains(context) { return "上下文范围为 1024 至 131072。" }
        if !(1...65536).contains(inputTokens) || !(1...8192).contains(outputTokens) {
            return "输入须为 1 至 65536，输出须为 1 至 8192。"
        }
        if outputTokens >= context || ((suites.contains(.performance) || suites.contains(.stress))
            && inputTokens + outputTokens > context) {
            return "请扩大上下文或减少输入与输出。"
        }
        if suites.contains(.long) && outputTokens > 256 { return "长文评测的输出上限为 256 token。" }
        if !(1...86400).contains(timeout) { return "超时范围为 1 至 86400 秒。" }
        if !(1...100).contains(repeats) || !(0...5).contains(warmup) { return "重复或预热次数超出范围。" }
        if !(1...16).contains(concurrency) { return "并发数范围为 1 至 16。" }
        if !(0...2_147_483_647).contains(seed) { return "种子范围为 0 至 2147483647。" }
        return nil
    }

    private var service: [String] {
        ["--backend", backend.rawValue] + (backend.endpoint == nil ? [] : ["--url", endpoint])
    }

    public var discovery: [String] { ["lab-models"] + service }

    public var arguments: [String] {
        var args = ["lab"] + service
        for model in models { args += ["--model", model] }
        for suite in LabSuite.allCases where suites.contains(suite) {
            args += ["--suite", suite.rawValue]
        }
        args += ["--repeat", String(repeats), "--context", String(context),
                 "--input-tokens", String(inputTokens), "--output-tokens", String(outputTokens),
                 "--warmup", String(warmup), "--seed", String(seed),
                 "--concurrency", suites.contains(.stress) ? String(concurrency) : "1"]
        if timeout != 120 { args += ["--timeout", String(timeout)] }
        if suites.contains(.custom) { args += ["--dataset", dataset] }
        if sweep { args.append("--quant-sweep") }
        return args
    }
}

public struct LabHistory: Decodable, Identifiable {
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
    public let p50, p95: Double
    public let n: Int
}

public struct LabSample: Decodable {
    public struct Call: Decodable {
        public let generationTps: Double?
        public let generationSource: String?
    }
    public let id, status, reason: String?
    public let `repeat`: Int?
    public let calls: [Call]?
}

public struct LabRow: Decodable {
    public let model, suite, status: String
    public let passed, judged, count, errors: Int
    public let reason: String?
    public let latencyS: LabLatency?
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
    public let context, inputTokens, outputTokens, seed, concurrency, timeout, warmup: Int?
    public let `repeat`: Int?
}

public struct LabReport: Decodable {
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
