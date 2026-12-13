import Foundation

/// A missing signal stays nil across recording, charting and export.
public struct LabTelemetrySample: Decodable {
    public let elapsedS, cpuPct, gpuPct, memoryPct, memoryUsedBytes, memoryTotalBytes: Double?
    public let externalPowerW, moeActiveExperts, swapUsedBytes: Double?
    public let powerW, temperatureC, bandwidthGbps, bandwidthPct: Double?
    public let memoryPressure, thermalState: String?
    public let throttled: Bool?
    public let sources: [String: String]?
    public let limitations: [String]?
}

public struct LabTelemetrySummary: Decodable {
    public struct PressureOnset: Decodable {
        public let elapsedS: Double
        public let swapGrowthBytes: Double?
        public let memoryPressure: String?
    }
    public let pressureOnset: PressureOnset?
    public let powerSource: String?
    public struct Reading: Decodable {
        public let n: Int?
        public let mean, min, max: Double?
    }
    public let samples: [LabTelemetrySample]?
    public let stats: [String: Reading]?
    public let count: Int?
    public let durationS, energyJ, joulesPerToken, energyCoveragePct, bandwidthPeakGbps: Double?
    public let thermalState: String?
    public let throttled: Bool?
    public let limitations: [String]?
}

public enum LabSignal: String, CaseIterable {
    case cpu = "cpu_pct", gpu = "gpu_pct", memory = "memory_used_bytes"
    case meter = "external_power_w", experts = "moe_active_experts", swap = "swap_used_bytes"
    case power = "power_w", temperature = "temperature_c", bandwidth = "bandwidth_gbps"

    public var title: String {
        switch self {
        case .cpu: return "CPU"
        case .gpu: return "GPU"
        case .memory: return tr("已用内存", "Memory used")
        case .meter: return tr("外部仪表", "External meter")
        case .experts: return tr("实测每 token 专家数", "Observed experts per token")
        case .swap: return tr("交换空间", "Swap")
        case .power: return tr("功耗", "Power")
        case .temperature: return tr("温度", "Temperature")
        case .bandwidth: return tr("内存带宽", "Memory bandwidth")
        }
    }

    public var unit: String {
        switch self {
        case .cpu, .gpu: return "%"
        case .memory, .swap: return "GiB"
        case .meter, .power: return "W"
        case .experts: return "experts/token"
        case .temperature: return "°C"
        case .bandwidth: return "GB/s"
        }
    }

    public func value(_ sample: LabTelemetrySample) -> Double? {
        switch self {
        case .cpu: return sample.cpuPct
        case .gpu: return sample.gpuPct
        case .memory: return sample.memoryUsedBytes.map { $0 / 1_073_741_824 }
        case .meter: return sample.externalPowerW
        case .experts: return sample.moeActiveExperts
        case .swap: return sample.swapUsedBytes.map { $0 / 1_073_741_824 }
        case .power: return sample.powerW
        case .temperature: return sample.temperatureC
        case .bandwidth: return sample.bandwidthGbps
        }
    }
}

public struct LabVariant: Decodable {
    public let backend, model, kvType, draft: String?
    public let context, concurrency, batch: Int?
}

public struct LabSoakPoint: Decodable {
    public let `repeat`: Int?
    public let elapsedS, generationTps, totalS: Double?
}

public struct LabSweepCurve: Decodable {
    public struct Point: Decodable {
        public let label: String
        public let x, y, ttftS, p95S, errorRate: Double?
    }
    public let kind, model, suite, metric: String
    public let points: [Point]
    public let knee, optimal: Int?

    public var title: String {
        switch kind {
        case "batch": return tr("批量大小", "Batch size")
        case "input", "input_tokens": return tr("输入长度", "Input sizes")
        case "output", "output_tokens": return tr("输出长度", "Output sizes")
        case "context": return tr("上下文", "Context")
        case "concurrency": return tr("并发", "Concurrency")
        case "kv": return tr("KV 缓存", "KV cache")
        case "runtime": return tr("运行时", "Runtime")
        case "speculative": return tr("推测解码", "Speculative decoding")
        default: return kind
        }
    }
}

public extension LabReport {
    var chartModels: [String] {
        var seen = Set<String>()
        return rows.map(\.model).filter { seen.insert($0).inserted }
    }
}

/// A radar is descriptive. Compare complete matching workloads only.
/// Quality stays on [0,1]. Performance uses the best observed value as one.
public struct LabRadar {
    public let models: [String]
    public let axes: [String]
    public let profiles: [[Double]]

    private static func comparableTokens(_ rows: [LabRow]) -> Bool {
        let traces = rows.map { row in (row.samples ?? []).flatMap { $0.calls ?? [] } }
        guard let first = traces.first, !first.isEmpty,
              first.allSatisfy({ $0.promptTokens != nil && $0.completionTokens != nil }) else { return false }
        return traces.dropFirst().allSatisfy { other in
            other.elementsEqual(first) { lhs, rhs in
                lhs.promptTokens == rhs.promptTokens && lhs.completionTokens == rhs.completionTokens &&
                lhs.cacheHits == rhs.cacheHits
            }
        }
    }

    public init(report: LabReport, models: [String]) {
        self.models = models
        var labels = [String]()
        var data = models.map { _ in [Double]() }
        let complete = report.rows.filter {
            $0.status == "complete" && $0.errors == 0 && ($0.unverified ?? 0) == 0
        }
        let rows = Dictionary(grouping: complete, by: \.suite)
        func add(_ suite: String, _ metric: String, _ name: String, ratio: Bool = false, lower: Bool = false) {
            guard let candidates = rows[suite], !models.isEmpty else { return }
            let common = models.compactMap { model in candidates.first { $0.model == model } }
            guard common.count == models.count, let base = common.first,
                  let digest = base.workload, !digest.isEmpty,
                  let n = base.metrics[metric]?.n, n > 0,
                  common.allSatisfy({
                      $0.workload == digest && $0.metrics[metric]?.n == n &&
                      $0.variant?.context == base.variant?.context &&
                      $0.variant?.concurrency == base.variant?.concurrency &&
                      $0.variant?.batch == base.variant?.batch &&
                      (metric != "generation_tps" || $0.generationSources == base.generationSources)
                  }) else { return }
            if ["performance", "stress"].contains(suite) && !Self.comparableTokens(common) { return }
            let values = common.compactMap { $0.metrics[metric]?.mean }
            guard values.count == models.count, values.allSatisfy({ $0.isFinite && $0 >= 0 }),
                  let minValue = values.min(), let maxValue = values.max(),
                  ratio || (lower ? minValue > 0 : maxValue > 0) else { return }
            labels.append(name)
            for i in values.indices {
                let score = ratio ? values[i] : (lower ? minValue / values[i] : values[i] / maxValue)
                data[i].append(min(1, score))
            }
        }
        for suite in report.suites {
            if let title = LabSuite(rawValue: suite)?.title {
                add(suite, "accuracy", title, ratio: true)
            }
        }
        add("performance", "generation_tps", tr("生成速度", "Generation"))
        add("performance", "ttft_s", tr("首段响应", "First text"), lower: true)
        add("performance", "total_s", tr("整题速度", "Completion"), lower: true)
        add("stress", "throughput_tps", tr("吞吐", "Throughput"))
        self.axes = labels
        self.profiles = data
    }
}

/// Compact numbers for images. Limit quality to genuinely scored, complete suites.
public struct LabCardData {
    public let speed, ttft, power, peakMemoryBytes: Double?
    public let passed, judged: Int
    public let estimated: Bool
    public let speedSuite: String?

    public init(report: LabReport, model: String) {
        let completed = report.rows.filter { $0.model == model && $0.status == "complete" && $0.errors == 0 }
        let performance = ["performance", "soak", "stress"].compactMap { suite in
            completed.first { $0.suite == suite && $0.metrics["generation_tps"]?.mean != nil }
        }.first
        speedSuite = performance?.suite
        speed = performance?.metrics["generation_tps"]?.mean
        ttft = performance?.metrics["ttft_s"]?.mean
        estimated = performance?.generationSources.contains("estimated") == true
        let observed = performance ?? completed.first
        power = observed?.metrics["power_w"]?.mean ?? observed?.telemetry?.stats?["power_w"]?.mean
        peakMemoryBytes = observed?.metrics["peak_memory_bytes"]?.mean
        let scored = completed.filter {
            (1...100_000_000).contains($0.judged) && $0.passed >= 0 &&
            $0.passed <= $0.judged && ($0.unverified ?? 0) == 0
        }
        passed = scored.reduce(0) { $0 + $1.passed }
        judged = scored.reduce(0) { $0 + $1.judged }
    }
}
