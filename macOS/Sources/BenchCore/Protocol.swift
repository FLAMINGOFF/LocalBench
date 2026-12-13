import Foundation

// Only project fields consumed by the UI. The CLI owns units, scoring and risk policy.
public func decode<T: Decodable>(_ type: T.Type, from data: Data) throws -> T {
    let decoder = JSONDecoder()
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    return try decoder.decode(type, from: data)
}

public struct Device: Decodable {
    public let chip, os, version, mlxLm, sqlite: String?
    public let ollama, docker, llamaServer: Bool?
    public let physical, available, diskFree, metal: Double?
}

public struct Model: Decodable {
    public init(name: String, backend: String) {
        self.name = name
        self.backend = backend
        version = nil
        engine = nil
        digest = nil
        weights = nil
    }

    public let name: String
    public let backend, version, engine, digest: String?
    public let weights: Double?
}

public struct HistoryItem: Decodable, Identifiable {
    public let run, status, preset: String
    public let reason: String?
    public let synthetic: Bool?
    public let created: String
    public var id: String { run }

    enum CodingKeys: CodingKey { case run, status, preset, reason, synthetic, created }

    public init(from decoder: Decoder) throws {
        let box = try decoder.container(keyedBy: CodingKeys.self)
        run = try box.decode(String.self, forKey: .run)
        status = try box.decode(String.self, forKey: .status)
        preset = try box.decode(String.self, forKey: .preset)
        reason = try box.decodeIfPresent(String.self, forKey: .reason)
        synthetic = try box.decodeIfPresent(Bool.self, forKey: .synthetic)
        if let timestamp = try? box.decode(Double.self, forKey: .created) {
            created = Date(timeIntervalSince1970: timestamp).formatted()
        } else {
            let stamp = try box.decode(String.self, forKey: .created)
            let formatter = ISO8601DateFormatter()
            formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            let date = formatter.date(from: stamp) ?? ISO8601DateFormatter().date(from: stamp)
            created = date?.formatted() ?? stamp
        }
    }
}

public struct Workload: Decodable {
    public let requests: Int
    public let longTokens, soakRounds: Int?
    public let extrapolated: Bool?
    public let lowerSeconds, upperSeconds: Double?
}

public struct Risk: Decodable {
    public let level: String
    public let reasons: [String]
    public let margin, peak, budget: Double?
    public let calibrationAllowed: Bool?
}

public struct PlanPreview: Decodable {
    public let configs: [String: Model]
    public let preflight: [String: [String: Risk]]
    public let workload: Workload
    public let seed: Int
    public let synthetic: Bool?

    public struct Row: Identifiable {
        public let side: String
        public let context: Int
        public let risk: Risk
        public var id: String { "\(side)-\(context)" }
    }

    public var rows: [Row] {
        preflight.keys.sorted().flatMap { side in
            (preflight[side] ?? [:]).map { context, risk in
                Row(side: side, context: Int(context) ?? 0, risk: risk)
            }.sorted { $0.context < $1.context }
        }
    }

    public var canCalibrate: Bool {
        !configs.isEmpty && configs.keys.allSatisfy { side in
            let checks = rows.filter { $0.side == side }
            guard let first = checks.first else { return false }
            let validLevels = checks.allSatisfy { ["ok", "near", "high"].contains($0.risk.level) }
            return validLevels && (first.risk.level != "high" || first.risk.calibrationAllowed == true)
        }
    }

    public var safeToSchedule: Bool {
        !configs.isEmpty && configs.keys.allSatisfy { preflight[$0]?.isEmpty == false }
            && rows.allSatisfy { $0.risk.level == "ok" }
    }
}

public struct Event: Decodable {
    public let sample: LabTelemetrySample?
    public let caseId, preview: String?
    public let round, caseIndex, caseTotal, requests, cases: Int?
    public let elapsedS, durationS: Double?
    public let model, suite: String?
    public let run, event, config, phase, status, reason: String?
    public let `case`: String?
    public let context, completed, total, inputTokens: Int?
    public let available, remainingSeconds, graceSeconds: Double?
    public let pressure: String?
    public let plannedS: Double?
    public let synthetic: Bool?
}

public struct ReportFiles: Decodable {
    public let csv: String?
    public let html, json: String
}

public struct Score: Decodable {
    public let passed, judged, planned: Int
    public let status: String
}

public struct Latency: Decodable {
    public let ttftS, totalS: Double?
}

public struct Verification: Decodable {
    public let status: String
    public let passed, judged, completed: Int?
    public let reasons: [String]?
}

public struct ConfigSummary: Decodable {
    public let name: String
    public let first, short: Latency
    public let zh, python: Score
    public let retrieval: [String: Verification]
    public let continuousContext: Int?
    public let soak: Verification
    public let goals: Verification?
}

public struct Attempt: Decodable {
    public let config, phase, status: String
    public let `case`: String
    public let context, round: Int
    public let reason, length, promptDigest: String?
    public let fields: [String]?
    public let metrics: Latency?
    public let session: String?

    public var pairingKey: String {
        tr("\(phase) · \(context) · \(`case`) · 第 \(round) 轮", "\(phase) · \(context) · \(`case`) · round \(round)")
    }
}

public struct Report: Decodable {
    public let run, status: String
    public let reason, parent: String?
    public let synthetic: Bool
    public let configs: [String: ConfigSummary]
    public let recommendations: [String]
    public let attempts: [Attempt]

    public func paired(_ phase: String) -> [String: [Attempt]] {
        Dictionary(grouping: attempts.filter { $0.phase == phase }, by: \.pairingKey)
    }
}
