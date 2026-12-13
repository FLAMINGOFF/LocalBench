import Foundation

public enum AdvisorNeed: String, CaseIterable, Identifiable {
    case chat, writing, coding, reasoning, long, vision, rag, agent
    public var id: String { rawValue }

    public var diagnostic: LabSuite {
        switch self {
        case .chat: return .instruction
        case .writing: return .bilingual
        case .coding: return .code
        case .reasoning: return .logic
        case .long: return .long
        case .vision: return .vision
        case .rag: return .rag
        case .agent: return .agent
        }
    }

    // Preserve the chosen backend, models and address. Never inherit a dataset,
    // external judge, preview consent or old experiments into an automatic sweep.
    public func sweep(using selection: LabDraft, quantized: Bool = false, cache: Bool = false) -> LabDraft? {
        let backend = selection.backend
        guard backend.supports(diagnostic), !selection.models.isEmpty,
              !cache || backend == .gguf else { return nil }
        var result = LabDraft()
        result.choose(backend)
        result.models = selection.models
        result.endpoint = selection.endpoint
        result.suites = [.performance, diagnostic]
        result.experiments.contexts = "2048,4096,8192"
        if backend.supports(.stress) {
            result.suites.insert(.stress)
            result.experiments.concurrencies = "1,2,4"
            result.tuning.batches = "1,2,4"
        }
        if cache { result.experiments.kvTypes = Set(LabExperiments.caches) }
        result.sweep = quantized
        return result
    }
}

public struct AdvisorReport: Decodable {
    public struct Point: Decodable, Identifiable {
        public let value: Int
        public let throughputTps, p95S: Double
        public let eligible: Bool
        public var id: Int { value }
    }
    public struct Choice: Decodable, Identifiable {
        public let id, model, run, backend, axis, suite, quantization: String
        public let context, batch, value: Int
        public let kv: String?
        public let throughputTps, p95S: Double
        public let points: [Point]
    }
    public struct Model: Decodable, Identifiable {
        public let id, model, cohort, suite, backend, run, quantization: String
        public let kv: String?
        public let accuracy: Double
        public let cases, context: Int
        public let recommended: Bool
    }
    public struct Comparison: Decodable, Identifiable {
        public let id, model, backend, axis, metric, suite, fromVersion, toVersion: String
        public let fromRun, toRun, fromDate, toDate: String
        public let context, pairs, positive, negative, ties: Int
        public let before, after, difference, medianDifference: Double
        public let deltaPct, adjustedP, p, savedGib: Double?
        public let regression, watch, significant: Bool
    }
    public struct Price: Decodable {
        public let perMillion, daily, monthly, annual: Double
    }
    public struct Costs: Decodable {
        public let api: Price
        public let local: Price?
        public let source, model, run: String?
        public let tokensPerJoule, hoursPerDay, annualSavings, breakEvenDays: Double?
        public let feasible: Bool
    }
    public let synthetic: Bool
    public let runs: [String]
    public let skipped: Int
    public let need, caveat: String
    public let choices: [Choice]
    public let recommendations: [TuningOption]?
    public let models: [Model]
    public let timeline, tradeoffs: [Comparison]
    public let costs: Costs
}

public struct TuningOption: Decodable, Identifiable {
    public static let goals = ["balanced", "throughput", "quality", "efficiency", "context", "latency"]
    public static let runtimes = ["ollama", "llama.cpp", "mlx", "lmstudio"]

    public static func title(_ goal: String) -> String {
        switch goal {
        case "balanced": return tr("均衡", "Balanced")
        case "throughput": return tr("吞吐量", "Throughput")
        case "quality": return tr("准确率", "Accuracy")
        case "efficiency": return tr("能效", "Efficiency")
        case "context": return tr("上下文", "Context")
        default: return tr("低延迟", "Latency")
        }
    }

    public let id, run, model, backend, suite, goal, quantization: String
    public let kv: String?
    public let row, context, width, candidates, support: Int
    public let score: Double
    public let maxP95: Double?
    public let throughputTps, p95S: Double?

    public var retestArguments: [String] {
        var args = ["retest", run, "--row", String(row), "--goal", goal]
        if let maximum = maxP95 { args += ["--max-p95", String(maximum)] }
        return args
    }
    public func parameters(_ runtime: String) -> [String] {
        ["parameters", run, "--row", String(row), "--runtime", runtime]
    }
}

public struct RetestResult: Decodable {
    public let verified: Bool
    public let reason, run: String
    public let before, after: Double?
}

public struct ParameterTemplate: Decodable {
    public let form, text, runtime: String
    public let manual: [String]
    public let synthetic, sameRuntime: Bool
}

public struct PerformanceDiagnosis: Decodable {
    public struct Finding: Decodable, Identifiable {
        public let id, level, action, source, evidence, run, model, code: String
        public let row: Int?
    }
    public let findings: [Finding]
    public let caveat: String
    public let checked, monitored, peerMatches: Int
}

public struct CapacityScenario: Decodable {
    public struct Projection: Decodable {
        public let size, weightsGib, cacheGib, reserveGib, workspaceGib, marginGib, futureMarginGib: Double
        public let growthPct, requiredGib: Double
        public let contextCeiling, bits, context, slots, layers, memory: Int
        public let runtime, kv, color: String
    }
    public struct Band: Decodable, Identifiable {
        public let id: String
        public let cells: [Projection]
    }
    public struct Observation: Decodable, Identifiable {
        public let id, model, quantization, kv, runtime, run: String
        public let throughputTps: Double
        public let context, memory: Int
    }
    public struct Offer: Decodable, Identifiable {
        public let id, chip: String
        public let memory: Int
        public let price, net, netDelta, marginDeltaGib: Double
        public let scenarioBreakEvenDays: Double?
        public let recommended, withinBudget, candidate: Bool
        public let projection: Projection
    }
    public struct Comparison: Decodable, Identifiable {
        public let id, source, cohort, chip, model: String
        public let count, memory: Int
        public let tps, costPerTps, speedPct, upgradeCost: Double
        public let bestValue: Bool
    }
    public let projection: Projection
    public struct Support: Decodable, Identifiable {
        public let runtime: String
        public let managed, explicitKv, slotsSupported: Bool
        public var id: String { runtime }
    }
    public let support: [Support]?
    public let matrix: [Band]?
    public let observed: [Observation]?
    public let contexts: [Int]?
    public let offers: [Offer]?
    public let comparisons: [Comparison]?
    public let caveat: String
    public let currency: String?
    public let warnings: [String]?
}
