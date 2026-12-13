import Foundation

public enum Preset: String, CaseIterable, Identifiable, Codable {
    case quick, standard, studio
    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .quick: return tr("快速检查", "Quick check")
        case .standard: return tr("日常对比", "Daily comparison")
        case .studio: return tr("大模型验证", "Large model validation")
        }
    }

    public var detail: String {
        switch self {
        case .quick: return tr("每套做 1 次首跑、1 次预热和 5 次短测。", "One first run, one warmup and five short tests per setup.")
        case .standard: return tr("快速检查后比较 20 道中文题，可加测 Python。", "Follow the quick check with 20 Chinese questions and optional Python tests.")
        case .studio: return tr("日常对比后每档检索 9 题，目标档通过后持续测试 30 分钟。", "Follow the daily test with 9 retrieval tasks per context. A passing target gets a 30-minute stability test.")
        }
    }
}

public struct Draft: Equatable, Codable {
    public static let tiers = [8192, 32768, 65536, 131072]
    public var a = ""
    public var b = ""
    public var compare = false
    public var preset = Preset.quick
    public var contexts = Set(tiers)
    public var soakAt = 32768
    public var sameDocument = false
    public var evidenceFile = ""
    public var python = false
    public var image = ""
    public var seed = ""
    public var mode = "experience"
    public var review = false
    public var recommended = false
    public var retainRaw = false
    public var maxTTFT = ""
    public var minZh = ""
    public var minPython = ""

    public init() {}

    public static var demo: Self {
        var draft = Self()
        draft.preset = .studio
        draft.a = "demo:a"
        draft.b = "demo:b"
        draft.compare = true
        return draft
    }

    public var valid: Bool {
        !a.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && (!compare || !b.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            && (seed.isEmpty || (0...2_147_483_647).contains(Int(seed) ?? -1))
            && (maxTTFT.isEmpty || (0...900).contains(Double(maxTTFT) ?? -1))
            && (preset == .quick || minZh.isEmpty || (0...20).contains(Int(minZh) ?? -1))
            && (preset == .quick || !python || minPython.isEmpty || (0...10).contains(Int(minPython) ?? -1))
            && (preset != .studio || (!contexts.isEmpty && (soakAt == 0 || contexts.contains(soakAt))))
            && (preset == .quick || !python || !image.isEmpty || a.hasPrefix("demo:"))
    }

    public func planArguments(file: URL) -> [String] {
        var args = ["plan", "--a", a, "--preset", preset.rawValue, "--out", file.path]
        if compare { args += ["--b", b, "--mode", mode] }
        if !evidenceFile.isEmpty { args += ["--evidence", evidenceFile] }
        if compare && preset == .studio && sameDocument { args.append("--same-document") }
        if review { args.append("--review") }
        if recommended { args += ["--sampling", "recommended"] }
        if retainRaw { args.append("--retain-raw") }
        if !maxTTFT.isEmpty { args += ["--max-ttft", maxTTFT] }
        if preset != .quick && !minZh.isEmpty { args += ["--min-zh", minZh] }
        if preset != .quick && python && !minPython.isEmpty {
            args += ["--min-python", minPython]
        }
        if !seed.isEmpty { args += ["--seed", seed] }
        if preset == .studio {
            let tiers = contexts.sorted().map { String($0) }.joined(separator: ",")
            args += ["--contexts", tiers, "--soak-at", String(soakAt)]
        }
        if preset != .quick && python {
            args.append("--python")
            if !image.isEmpty { args += ["--image", image] }
        }
        return args
    }
}

public struct NightWindow {
    public var zone = TimeZone.current.identifier
    public var start = Date().addingTimeInterval(3600)
    public var end = Date().addingTimeInterval(36000)

    public init() {}

    public var valid: Bool {
        start < end && end > Date() && TimeZone(identifier: zone) != nil
    }

    public func arguments(file: URL) -> [String] {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: zone)
        formatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ssXXX"
        return [
            "schedule", file.path, "--zone", zone,
            "--start", formatter.string(from: start),
            "--end", formatter.string(from: end)
        ]
    }
}
