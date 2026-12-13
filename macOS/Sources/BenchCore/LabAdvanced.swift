import Foundation

public struct LabExtensions: Codable, Equatable {
    public var inputSizes = ""
    public var outputSizes = ""
    public var passK = 0
    public var judges: [LabPeer] = []
    public var priorities = [String: Int]()
    // Optional storage keeps earlier presets decodable.
    private var automatic: Bool?
    private var source, pair: String?
    public var autoConcurrency: Bool {
        get { automatic ?? false }
        set { automatic = newValue }
    }
    public var powerSource: String {
        get { source ?? "auto" }
        set { source = newValue }
    }
    public var powerPair: String {
        get { pair ?? "" }
        set { pair = newValue.isEmpty ? nil : newValue }
    }

    public init() {}

    private func valid(_ csv: String, maximum: Int) -> Bool {
        guard !csv.isEmpty else { return true }
        let parts = csv.components(separatedBy: ",")
        let values = parts.compactMap { Int($0.trimmingCharacters(in: .whitespaces)) }
        return parts.count <= 16 && parts.count == Set(values).count
            && values.allSatisfy { (1...maximum).contains($0) }
    }

    public func issue(for draft: LabDraft) -> String? {
        if autoConcurrency && draft.concurrent && (draft.concurrency < 2 || !draft.experiments.concurrencies.isEmpty) {
            return tr("自动扫描需要并发上限至少为 2，并清空手动档位。", "Set a concurrency limit of at least 2 and clear the manual sweep.")
        }
        if !valid(inputSizes, maximum: 65536) || !valid(outputSizes, maximum: 8192) {
            return tr("输入或输出扫描值无效。", "Check the input and output sweep values.")
        }
        if !inputSizes.isEmpty && draft.suites.isDisjoint(with: [.performance, .prefill, .prefix]) {
            return tr("扫描输入需要性能、预填充或前缀测试。", "Input sweeps require Performance, Prefill or Prefix.")
        }
        if !outputSizes.isEmpty && draft.suites.isDisjoint(with: [.performance, .decode]) {
            return tr("扫描输出需要性能或解码测试。", "Output sweeps require Performance or Decode.")
        }
        if !(0...max(1, draft.repeats)).contains(passK) {
            return tr("Pass@k 的 k 不能超过重复次数。", "Pass@k cannot exceed repetitions.")
        }
        if passK > 0 && draft.suites.isSubset(of: [.performance, .stress, .prefill, .decode, .soak, .resident,
                                                    .mixed, .prefix, .conversation, .startup, .embedding, .reranker]) {
            return tr("请选择需要评分的套件。", "Select a graded suite for Pass@k.")
        }
        let ids = judges.map { $0.model + "\n" + $0.endpoint } + [draft.tuning.judgeModel + "\n" + draft.tuning.judgeURL]
        if draft.tuning.judge && (judges.count > 4 || judges.contains(where: { !$0.valid }) || Set(ids).count != ids.count) {
            return tr("请检查其他评委的名称和本机地址。", "Check the additional judges and local URLs.")
        }
        return nil
    }

    public func arguments(for draft: LabDraft) -> [String] {
        var args: [String] = []
        if autoConcurrency && draft.concurrent { args.append("--auto-concurrency") }
        if draft.backend != .demo && powerSource != "auto" { args += ["--power-source", powerSource] }
        if draft.backend != .demo && draft.backend.endpoint == nil && !powerPair.isEmpty {
            args += ["--power-pair", powerPair]
        }
        if !inputSizes.isEmpty { args += ["--input-sizes", inputSizes.replacingOccurrences(of: " ", with: "")] }
        if !outputSizes.isEmpty { args += ["--output-sizes", outputSizes.replacingOccurrences(of: " ", with: "")] }
        if passK > 0 { args += ["--pass-k", String(passK)] }
        if draft.tuning.judge {
            for judge in judges {
                args += ["--judge-peer", judge.model, "--judge-peer-url", judge.endpoint]
            }
        }
        if draft.suites.contains(.coding), !draft.experiments.judgeImage.isEmpty,
           !(draft.suites.contains(.custom) && LabExperiments.sandboxFormats.contains(draft.experiments.format)) {
            args += ["--judge-image", draft.experiments.judgeImage]
        }
        return args
    }
}

public extension LabDraft {
    func priority(_ model: String) -> Int { advanced.priorities[model] ?? 0 }

    var orderedModels: [String] {
        let levels = advanced.priorities
        return models.sorted { (levels[$0] ?? 0) > (levels[$1] ?? 0) }
    }

    mutating func prioritize(_ model: String, value: Int) {
        guard models.contains(model), (-1...1).contains(value) else { return }
        if value == 0 { advanced.priorities.removeValue(forKey: model) }
        else { advanced.priorities[model] = value }
        models = orderedModels
    }

    mutating func shift(_ model: String, by offset: Int) {
        guard let index = models.firstIndex(of: model), offset == -1 || offset == 1,
              models.indices.contains(index + offset) else { return }
        let next = priority(models[index + offset])
        models.swapAt(index, index + offset)
        prioritize(model, value: next)
    }

    mutating func removeModel(_ name: String) {
        models.removeAll { $0 == name }
        advanced.priorities.removeValue(forKey: name)
    }

    var canExportPatches: Bool {
        backend != .demo && suites == [.custom] && experiments.format == "swe-bench-verified"
            && repeats == 1 && models.count == 1 && !sweep && !experiments.autoRuntime
            && experiments.peers.isEmpty && experiments.contexts.isEmpty && experiments.kvTypes.isEmpty
            && experiments.draft.isEmpty && advanced.inputSizes.isEmpty && advanced.outputSizes.isEmpty
    }
}

public struct SWEStats: Decodable {
    public let run, predictionsSha256: String
    public let selectionVerified: Bool
    public let submitted, completed, resolved, unresolved, errors, emptyPatch, incomplete, totalInstances: Int
    public let resolveRate: Double
}

public struct SWEArtifact: Decodable {
    public let sha256: String?
}
