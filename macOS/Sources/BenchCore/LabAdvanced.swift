import Foundation

public struct LabExtensions: Codable, Equatable {
    public var inputSizes = ""
    public var outputSizes = ""
    public var passK = 1
    public var judges: [LabPeer] = []
    public var priorities = [String: Int]()

    public init() {}

    private func valid(_ csv: String, maximum: Int) -> Bool {
        guard !csv.isEmpty else { return true }
        let parts = csv.components(separatedBy: ",")
        let values = parts.compactMap { Int($0.trimmingCharacters(in: .whitespaces)) }
        return parts.count <= 16 && parts.count == Set(values).count
            && values.allSatisfy { (1...maximum).contains($0) }
    }

    public func issue(for draft: LabDraft) -> String? {
        if !valid(inputSizes, maximum: 65536) || !valid(outputSizes, maximum: 8192) {
            return tr("输入或输出扫描值无效。", "Check the input and output sweep values.")
        }
        if !(1...max(1, draft.repeats)).contains(passK) {
            return tr("Pass@k 的 k 不能超过重复次数。", "Pass@k cannot exceed repetitions.")
        }
        if draft.tuning.judge && judges.contains(where: { !$0.valid }) {
            return tr("请检查其他评委的名称和本机地址。", "Check the additional judges and local URLs.")
        }
        return nil
    }

    public func arguments(for draft: LabDraft) -> [String] {
        var args: [String] = []
        if !inputSizes.isEmpty { args += ["--input-sizes", inputSizes.replacingOccurrences(of: " ", with: "")] }
        if !outputSizes.isEmpty { args += ["--output-sizes", outputSizes.replacingOccurrences(of: " ", with: "")] }
        if passK > 1 { args += ["--pass-k", String(passK)] }
        if draft.tuning.judge {
            for judge in judges {
                args += ["--judge-peer", judge.model, "--judge-peer-url", judge.endpoint]
            }
        }
        if draft.suites.contains(.coding), !draft.experiments.judgeImage.isEmpty, !args.contains("--judge-image"),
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

