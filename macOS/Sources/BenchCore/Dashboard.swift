import Foundation

public struct DashboardRecord: Decodable, Identifiable {
    public let run, created, chip, status: String
    public let mode, model, grade: String?
    public let overall, hardwareScore, modelScore: Double?
    public var id: String { run }
}

public struct DashboardScore: Equatable {
    public enum Kind: Equatable { case overall, hardware, model, component(String) }
    public let value: Double
    public let kind: Kind

    public init?(_ report: CheckupReport) {
        guard report.status == "completed" else { return nil }
        if let value = report.overall {
            self.kind = .overall
            self.value = value
        } else if let value = report.hardware?.overall {
            self.kind = .hardware
            self.value = value
        } else if let value = report.modelScore {
            self.kind = .model
            self.value = value
        } else {
            // Quick has no overall grade. Display a named measurement, never a substitute composite.
            let scores = report.hardware?.scores ?? []
            guard let first = scores.first(where: { $0.value != nil }), let value = first.value else { return nil }
            self.kind = .component(first.axis)
            self.value = value
        }
        guard (0...100).contains(value) else { return nil }
    }
}

public struct LocalCertificate: Decodable, Identifiable {
    public let id, run, chip, status, created, source, cohort, verificationUrl: String
    public let physical: Double
    public let valid: Bool
    public let grade, html, json: String?
    public let score, percentile: Double?
    public let sampleCount: Int
    public let mode: String?
    public let scores: [CheckupReport.Score]?
    public let issues: [String]

    public static func identifier(in url: URL) -> String? {
        let raw = url.absoluteString
        let allowed = ["localbench://certificate/", "https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site/#verify="]
        guard let prefix = allowed.first(where: { raw.hasPrefix($0) }) else { return nil }
        let candidate = String(raw.dropFirst(prefix.count))
        guard candidate.utf8.count == 64,
              candidate.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else { return nil }
        return candidate
    }

    public var localJSON: URL? {
        guard source == "local", canShare, let json, json.hasPrefix("/"),
              !(json as NSString).pathComponents.contains("..") else { return nil }
        let url = URL(fileURLWithPath: json).standardizedFileURL
        guard url.lastPathComponent == id + ".json" else { return nil }
        return url
    }

    public var canShare: Bool {
        guard valid, status == "complete", !id.isEmpty, let score, (0...100).contains(score),
              ["local", "verified_local", "user_submitted"].contains(source),
              let url = URL(string: verificationUrl),
              Self.identifier(in: url) == id else { return false }
        return true
    }
}

public struct StandardModel: Decodable {
    public let id, repo, filename, path, sha256, url: String
    public let bytes: Int64
    public let installed, verified: Bool
}

/// A single live observation, independent of any benchmark. Samples never leave memory.
public struct DashboardReading: Equatable {
    public let cpu, gpu, memory: Double?

    public init(cpu: Double?, gpu: Double?, memory: Double?) {
        func percent(_ value: Double?) -> Double? {
            guard let value, (0...100).contains(value) else { return nil }
            return value
        }
        self.cpu = percent(cpu)
        self.gpu = percent(gpu)
        self.memory = percent(memory)
    }
}

public struct ProcessorTicks {
    let work: UInt64
    let idle: UInt64
    public init(work: UInt64, idle: UInt64) {
        self.work = work
        self.idle = idle
    }

    public func utilization(since previous: ProcessorTicks?) -> Double? {
        guard let previous, previous.work <= work, previous.idle <= idle else { return nil }
        let delta = Double(work - previous.work)
        let elapsed = delta + Double(idle - previous.idle)
        return elapsed > 0 ? 100 * delta / elapsed : nil
    }
}
