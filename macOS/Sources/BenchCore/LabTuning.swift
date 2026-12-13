import Foundation

public struct LabTuning: Codable, Equatable {
    public var temperature = 0.0
    public var topP = 1.0
    public var topK = 0
    public var think = false
    public var batches = ""
    public var preview = false
    public var taskLanguage = "all"
    public var difficulty = "all"
    public var judge = false
    public var judgeModel = ""
    public var judgeURL = "http://127.0.0.1:1234/v1"

    public init() {}

    public func issue(for request: LabDraft) -> String? {
        guard (0...2).contains(temperature), topP > 0, topP <= 1, (0...1000).contains(topK) else {
            return tr("请检查采样参数。", "Check the sampling controls.")
        }
        let backends = request.experiments.peers.map(\.backend) + [request.backend]
        if !batches.isEmpty {
            let supported = !request.suites.isDisjoint(with: [.performance, .prefill, .decode, .embedding])
            if !supported || backends.contains(.mlx) || backends.contains(.ollama) {
                return tr("批量扫描需要 GGUF 或兼容服务，并选择推理性能、预填充、解码或向量检索。",
                          "Batch sweeps need GGUF or a compatible service and inference, prefill, decoding or embeddings.")
            }
            let parts = batches.components(separatedBy: ",")
            let parsed = parts.compactMap { Int($0.trimmingCharacters(in: .whitespaces)) }
            if Set(parsed).count != parts.count || !parsed.allSatisfy({ (1...16).contains($0) }) {
                return tr("批量大小应在 1 至 16 之间，且不重复。", "Batch sizes must be distinct integers from 1 to 16.")
            }
        }
        if request.suites.contains(.resident) {
            let count = request.models.count + request.experiments.peers.count
            if !(2...8).contains(count) || request.sweep || request.experiments.autoRuntime {
                return tr("驻留测试需手动指定 2 至 8 个模型，并关闭自动量化与跨框架匹配。",
                          "Select 2–8 models explicitly for residency. Turn off automatic matching and quantization sweeps.")
            }
        }
        let apiOnly = ["mteb", "beir", "mmmu", "mathvista", "docvqa"]
        if request.suites.contains(.custom), apiOnly.contains(request.experiments.format),
           backends.contains(where: { !$0.supports(.vision) }) {
            return tr("此题库需本机兼容服务。", "Use a compatible local service for this dataset.")
        }
        if judge && !LabPeer(backend: .openai, model: judgeModel, endpoint: judgeURL).valid {
            return tr("请指定评委模型及其本机回环地址。", "Specify a judge model and local loopback URL.")
        }
        return nil
    }

    public func arguments(for request: LabDraft) -> [String] {
        var args = [String]()
        if !batches.isEmpty { args += ["--batches", batches.replacingOccurrences(of: " ", with: "")] }
        if temperature != 0 { args += ["--temperature", String(temperature)] }
        if topP != 1 { args += ["--top-p", String(topP)] }
        if topK != 0 { args += ["--top-k", String(topK)] }
        if think { args.append("--think") }
        if preview { args.append("--preview") }
        if taskLanguage != "all" { args += ["--task-language", taskLanguage] }
        if difficulty != "all" { args += ["--difficulty", difficulty] }
        if judge { args += ["--judge-model", judgeModel, "--judge-url", judgeURL] }
        return args
    }
}

public struct LabPercentiles: Decodable {
    public let p50, p90, p95, p99, p999: Double?
    public let n: Int?
}

public struct LabPlan: Decodable {
    public let models, rows, rounds, cases, requests, soakSeconds: Int
    public let estimatedSeconds: Double?
    public let warnings: [String]
}

public struct LabModelInfo: Decodable, Identifiable {
    public let backend, model: String
    public let fields: [String: String]
    public var id: String { backend + model }
}

public extension LabDraft {
    func modelDetails(for model: String) -> [String] {
        var args = ["lab-info", "--backend", backend.rawValue, "--model", model]
        if backend.endpoint != nil { args += ["--url", endpoint] }
        return args
    }

    mutating func move(_ source: String, before target: String) {
        guard source != target, let from = models.firstIndex(of: source),
              let to = models.firstIndex(of: target) else { return }
        let targetLevel = priority(target)
        models.remove(at: from)
        models.insert(source, at: from < to ? to - 1 : to)
        prioritize(source, value: targetLevel)
    }
}

public enum LabHistoryAction: String {
    case archive, restore, delete

    public func arguments(_ ids: [String]) -> [String] {
        ["lab-manage", rawValue] + ids
    }
}

public struct LabHistoryChange: Decodable {
    public let affected: Int
}

public extension LabReport {
    func retryArguments(rows indices: Set<Int>) -> [String]? {
        guard !indices.isEmpty, indices.allSatisfy({ rows.indices.contains($0) && rows[$0].status != "complete" }) else { return nil }
        return ["lab-resume", run, "--retry-rows", indices.sorted().map { String($0) }.joined(separator: ",")]
    }
}
