import Foundation

public struct CheckupRecord: Decodable, Identifiable {
    public let run, status, created, chip: String
    public let model, grade: String?
    public let overall: Double?
    public let verifiedContext: Int?
    public var id: String { run }
}

public struct CheckupReport: Decodable {
    public struct Score: Decodable, Identifiable {
        public let axis: String
        public let weight: Int
        public let value: Double?
        public var id: String { axis }
    }

    public struct Alert: Decodable, Identifiable {
        public let metric, unit: String
        public let before, after, change: Double
        public var id: String { metric }
    }

    public struct ModelProbe: Decodable, Identifiable {
        public let model, digest, backend, status: String
        public let weights: Double
        public let quantization: String?
        public var id: String { backend + model + digest }
    }

    public struct Window: Decodable, Identifiable {
        public let context: Int
        public let status: String
        public var id: Int { context }
    }

    public struct DeviceData: Decodable {
        public let joulesPerToken, energyCoveragePct: Double?
        public let throttled: Bool?
        public let sources: [String: String]?
    }

    public struct Reference: Decodable {
        public let backend, quantization, digest: String?
        public let weights: Double?
    }

    public let run, status, created, chip, fingerprint: String
    public let model, grade, previous, failure: String?
    public let overall, generationTps, ttftS: Double?
    public let verifiedContext: Int?
    public let probeStopped: Bool?
    public let scores: [Score]
    public let regressions: [Alert]
    public let identity: Reference
    public let telemetry: DeviceData
    public let models: [ModelProbe]
    public let contexts: [Window]
    public let largestModel: ModelProbe?
    public let bottlenecks, missing: [String]
}
