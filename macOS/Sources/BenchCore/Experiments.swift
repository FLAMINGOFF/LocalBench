import Foundation

public struct LabPeer: Equatable, Codable, Identifiable {
    public let id: UUID
    public var backend: LabBackend
    public var model: String
    public var endpoint: String

    public init(backend: LabBackend, model: String = "", endpoint: String? = nil) {
        self.id = UUID()
        self.backend = backend
        self.model = model
        self.endpoint = endpoint ?? backend.endpoint ?? ""
    }

    public var valid: Bool {
        var request = LabDraft()
        request.choose(backend)
        request.endpoint = endpoint
        return request.endpointError == nil && !model.trimmingCharacters(in: .whitespaces).isEmpty
    }
}

public struct LabExperiments: Equatable, Codable {
    public static let formats = ["jsonl", "mmlu-pro", "c-eval", "cmmlu", "gsm8k", "math-500",
                                 "humaneval", "mbpp", "humaneval-plus", "mbpp-plus", "longbench", "ruler", "bfcl", "mmbench", "ocrbench",
                                 "gpqa-diamond", "bbh", "arc", "hellaswag", "aime", "imo", "olympiadbench",
                                 "evalplus", "livecodebench", "swe-bench-verified", "ifeval", "longbench-v2",
                                 "infinitebench", "mmmu", "mathvista", "docvqa", "mteb", "beir", "truthfulqa", "halueval", "rag"]
    public static let sandboxFormats = ["humaneval", "mbpp", "humaneval-plus", "mbpp-plus", "evalplus", "livecodebench"]
    public static let caches = ["f16", "q8_0", "q4_0"]

    public var format = "jsonl"
    public var limit: Int?
    public var duration = 60
    public var contexts = ""
    public var concurrencies = ""
    public var kvTypes = Set<String>()
    public var draft = ""
    public var autoRuntime = false
    public var peers: [LabPeer] = []
    public var judgeImage = ""

    public init() {}

    private func valid(_ text: String, range: ClosedRange<Int>) -> Bool {
        if text.isEmpty { return true }
        let parts = text.components(separatedBy: ",")
        let numbers = parts.compactMap { Int($0.trimmingCharacters(in: .whitespaces)) }
        return parts.count <= 16 && Set(numbers).count == parts.count && numbers.allSatisfy(range.contains)
    }

    public func issue(for request: LabDraft) -> String? {
        if !valid(contexts, range: 1024...131072) {
            return tr("请填写最多 16 个不同的上下文长度，范围 1024 至 131072。", "Enter up to 16 different context lengths from 1024 to 131072.")
        }
        if request.concurrent && !valid(concurrencies, range: 1...16) {
            return tr("请填写 1 至 16 之间不重复的并发数。", "Enter unique concurrency values between 1 and 16.")
        }
        if request.suites.contains(.soak) && !(1...86400).contains(duration) {
            return tr("持续时间须在 1 至 86400 秒之间。", "Duration must be between 1 and 86400 seconds.")
        }
        if let limit, !(0...100000).contains(limit) {
            return tr("题量应在 0 至 100000 之间。", "Use 0 to 100000 questions.")
        }
        let backends = peers.map(\.backend) + [request.backend]
        if backends.contains(where: { backend in request.suites.contains { !backend.supports($0) } }) {
            return tr("所选套件与部分入口不兼容。", "Some backends do not support the selected suites.")
        }
        if request.suites.contains(.custom), format == "bfcl", backends.contains(where: { !$0.supports(.tools) }) {
            return tr("BFCL 需要支持工具调用的入口。", "BFCL requires a backend with tool calling.")
        }
        if (!kvTypes.isEmpty || !draft.isEmpty) && (!peers.isEmpty || autoRuntime) {
            return tr("请分开执行 GGUF 专项与跨框架测试。", "Run GGUF experiments and cross-runtime tests separately.")
        }
        let endpoints = peers.filter { $0.backend.endpoint != nil }
        for peer in endpoints where endpoints.contains(where: {
            $0.backend == peer.backend && $0.endpoint != peer.endpoint
        }) {
            return tr("同种服务只能使用一个对照地址。", "Use one comparison URL per backend.")
        }
        let contextCount = contexts.components(separatedBy: ",").count
        let widths = concurrencies.components(separatedBy: ",").count
        let batches = request.tuning.batches.components(separatedBy: ",").count
        let variants = contextCount * max(1, kvTypes.count) * (draft.isEmpty ? 1 : 2)
        let parallel = request.suites.intersection([.stress, .mixed]).count
        let batched = request.suites.intersection([.performance, .prefill, .decode, .embedding]).count
        let extra = parallel * (widths - 1) + batched * (batches - 1)
        let aggregate = request.suites.contains(.resident) ? 1 : 0
        let perModel = request.suites.count + extra - aggregate
        let rows = variants * (perModel * (request.models.count + peers.count) + aggregate)
        if rows > 512 {
            return tr("最多 512 组结果，请减少模型、套件或扫描档位。", "Reduce the number of models, suites or sweep values to fit 512 results.")
        }
        if peers.contains(where: { !$0.valid }) { return tr("请检查对照模型和服务地址。", "Check the comparison models and service URLs.") }
        if request.backend == .demo && (!peers.isEmpty || autoRuntime) {
            return tr("合成回放不能与真实模型混测。", "Synthetic and real models require separate runs.")
        }
        if !draft.isEmpty && request.backend == .gguf && !draft.hasPrefix("/") {
            return tr("请指定草稿模型的本地绝对路径。", "Enter an absolute path to the local draft model.")
        }
        return nil
    }

    public func arguments(for request: LabDraft) -> [String] {
        var args = [String]()
        if let limit { args += ["--limit", String(limit)] }
        if request.suites.contains(.soak) { args += ["--duration", String(duration)] }
        if request.suites.contains(.custom) {
            args += ["--format", format]
            if Self.sandboxFormats.contains(format) && !judgeImage.isEmpty {
                args += ["--judge-image", judgeImage]
            }
        }
        if !contexts.isEmpty { args += ["--contexts", contexts.replacingOccurrences(of: " ", with: "")] }
        if request.concurrent && !concurrencies.isEmpty {
            args += ["--concurrencies", concurrencies.replacingOccurrences(of: " ", with: "")]
        }
        if request.backend == .gguf || request.backend == .demo {
            if !kvTypes.isEmpty {
                args += ["--kv-types", Self.caches.filter { kvTypes.contains($0) }.joined(separator: ",")]
            }
            if !draft.isEmpty { args += ["--draft", draft] }
        }
        if autoRuntime { args.append("--auto-runtime") }
        for peer in peers {
            args += ["--peer", peer.backend.rawValue + "=" + peer.model]
            if peer.backend.endpoint != nil {
                args += ["--peer-url", peer.backend.rawValue + "=" + peer.endpoint]
            }
        }
        return args
    }
}

public struct SavedPlan: Identifiable, Codable {
    public let id: UUID
    public let name: String
    public let lab: LabDraft?
    public let classic: Draft?

    public init(name: String, lab: LabDraft? = nil, classic: Draft? = nil) {
        self.id = UUID()
        self.name = name
        self.lab = lab
        self.classic = classic
    }
}

public struct PersonalLibrary: Codable {
    public var favorites = [LabPeer]()
    public var plans = [SavedPlan]()

    public init() {}

    private static let key = "LocalBench.library.1"

    public static func load(_ defaults: UserDefaults = .standard) -> PersonalLibrary {
        guard let data = defaults.data(forKey: key),
              let value = try? JSONDecoder().decode(Self.self, from: data) else { return Self() }
        return value
    }

    public func save(_ defaults: UserDefaults = .standard) {
        if let data = try? JSONEncoder().encode(self) { defaults.set(data, forKey: Self.key) }
    }
}
