import Foundation

public struct Discovery: Decodable, Identifiable {
    public let backend: String
    public let models: [String]
    public let url, error: String?
    public var id: String { backend + (url ?? "") }
}

public struct Insights: Decodable {
    public struct Record: Decodable, Identifiable {
        public let id, chip, backend, model, quantization, source, cohort: String
        public let memoryGib, context, inputTokens, outputTokens, count: Int
        public let generationTps, ttftS, totalS: Double
        public let created, run: String?
        public let issue: Int?
        public let comparable: Bool
    }

    public struct Recommendation: Decodable, Identifiable {
        public let id, model, quantization, backend, source, reason, fit: String
        public let weightsGib, generationTps, requiredGib: Double?
        public let need: String?
        public let context, evidenceCount: Int?
    }

    public struct Upgrade: Decodable, Identifiable {
        public let id, model, quantization, backend, source, fromChip, toChip: String
        public let fromMemoryGib, toMemoryGib, memoryGibDelta, fromCount, toCount, context: Int
        public let fromTps, toTps, speedPct: Double
        public let efficiencyPct, costPerTps: Double?
    }

    public struct Trend: Decodable, Identifiable {
        public struct Point: Decodable, Identifiable {
            public let run, created: String
            public let generationTps, ttftS: Double
            public var id: String { run }
        }
        public let id, model, backend, quantization, chip: String
        public let memoryGib: Int
        public let points: [Point]
        public let changePct: Double?
    }

    public struct Comparison: Decodable, Identifiable {
        public struct Point: Decodable {
            public let chip: String
            public let memoryGib, count: Int
            public let generationTps, ttftS: Double
        }
        public let id, model, backend, quantization, source, cohort: String
        public let points: [Point]
    }

    public let chip, caveat: String
    public let memoryGib: Int
    public let availableGib, budgetGib, reserveGib: Double?
    public let families: [String]
    public let records: [Record]
    public let recommendations: [Recommendation]
    public let need: String?
    public let needs: [String]?
    public let context: Int?
    public let upgrades: [Upgrade]?
    public let trends: [Trend]
    public let comparisons: [Comparison]
}

public struct PublishedVersion: Decodable {
    public let tagName: String
    public var releaseURL: URL? {
        guard version(tagName) != nil else { return nil }
        return URL(string: "https://github.com/FLAMINGOFF/LocalBench/releases/tag/" + tagName)
    }

    private func version(_ text: String) -> [Int]? {
        let raw = text.hasPrefix("v") ? String(text.dropFirst()) : text
        let parts = raw.components(separatedBy: ".")
        guard parts.count == 3, parts.allSatisfy({ $0.allSatisfy { $0.isASCII && $0.isNumber } }) else {
            return nil
        }
        let numbers = parts.compactMap { Int($0) }
        return numbers.count == 3 ? numbers : nil
    }

    public func isNewer(than current: String) -> Bool {
        guard let remote = version(tagName), let local = version(current) else { return false }
        return local.lexicographicallyPrecedes(remote)
    }
}
