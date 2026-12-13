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
    public let models: [Model]
    public let timeline, tradeoffs: [Comparison]
    public let costs: Costs
}
