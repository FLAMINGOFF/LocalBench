import BenchCore
import SwiftUI

@MainActor
struct LabResults: View {
    @EnvironmentObject var app: Workspace
    let report: LabReport
    @State private var suite = ""
    @State private var metric = "generation_tps"

    private var suites: [String] {
        let known = LabSuite.allCases.map(\.rawValue).filter { report.suites.contains($0) }
        return known + report.suites.filter { !known.contains($0) }
    }

    private var rows: [LabRow] {
        report.rows.filter { $0.suite == suite }
    }

    private var metrics: [String] {
        let values = Set(rows.flatMap { $0.metrics.keys })
        let preferred = ["generation_tps", "ttft_s", "throughput_tps", "total_s", "accuracy", "prompt_tokens", "completion_tokens"]
        return preferred.filter { values.contains($0) } + values.subtracting(preferred).sorted()
    }

    private var maximum: Double {
        let stats = rows.compactMap { $0.metrics[metric] }
        return max(stats.compactMap { $0.high ?? $0.mean }.max() ?? 0, 0.000001)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                heading
                if !rows.isEmpty {
                    comparison
                    details
                } else if report.rows.isEmpty {
                    Text("未产生测量记录。").foregroundStyle(.secondary)
                }
            }.padding(22).disabled(app.busy)
        }
        .onAppear { suite = suites.first ?? "" }
        .onChange(of: suite) { value in
            if value == "stress" && metrics.contains("throughput_tps") {
                metric = "throughput_tps"
            } else if value != "stress" && metrics.contains("accuracy") {
                metric = "accuracy"
            } else if value == "performance" || !metrics.contains(metric) || metric == "throughput_tps" {
                metric = metrics.first ?? ""
            }
        }
    }

    private var heading: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(labBackend(report.backend)).font(.title2.bold())
                Text(label(report.status)).foregroundStyle(.secondary)
                Spacer()
                Text(labDate(report.created)).foregroundStyle(.secondary)
            }
            if let config = report.settings {
                HStack {
                    if let context = config.context { Text("上下文 \(context)") }
                    if let runs = config.repeat { Text("重复 \(runs) 次") }
                    if let seed = config.seed { Text("种子 " + String(seed)) }
                    if report.quantSweep == true { Text("量化对比") }
                    Spacer()
                    if let version = report.version { Text("v" + version) }
                }.font(.callout).foregroundStyle(.secondary)
            }
            if let reason = report.reason, !reason.isEmpty {
                Text(reason).foregroundStyle(.orange).textSelection(.enabled)
            }
            if report.synthetic {
                Label("合成回放 · 数据仅用于验证工作流。", systemImage: "info.circle.fill")
                    .foregroundStyle(.orange)
            }
            if app.labImported {
                Label("外部报告 · 只读展示，未核实来源。", systemImage: "doc").foregroundStyle(.secondary)
            }
            HStack {
                Button("打开 JSON") { app.loadLabReport() }
                if !app.labImported {
                    Button("打开离线 HTML") { app.exportLabReport(open: true) }
                    Button("导出 HTML 与 JSON") { app.exportLabReport() }
                    if !report.communityRows.isEmpty {
                        Spacer()
                        Button { app.labTab = .community } label: {
                            Label("分享至社区…", systemImage: "square.and.arrow.up")
                        }
                    }
                }
            }
        }
    }

    private var comparison: some View {
        Panel("模型对比", icon: "chart.bar.fill") {
            HStack(spacing: 24) {
                Picker("评测", selection: $suite) {
                    ForEach(suites, id: \.self) { key in Text(labTitle(key)).tag(key) }
                }
                if !metrics.isEmpty {
                    Picker("指标", selection: $metric) {
                        ForEach(metrics, id: \.self) { key in Text(metricTitle(key)).tag(key) }
                    }
                }
            }
            ForEach(rows.indices, id: \.self) { index in
                let row = rows[index]
                let stat = row.metrics[metric]
                VStack(alignment: .leading, spacing: 7) {
                    HStack {
                        Text(row.model).font(.headline).lineLimit(1).truncationMode(.middle)
                            .help(row.model)
                        Spacer()
                        if row.judged > 0 {
                            Text("答对 \(row.passed) / \(row.judged)").monospacedDigit()
                        }
                        Text(label(row.status)).font(.callout).foregroundStyle(.secondary)
                    }
                    if let stat, let mean = stat.mean {
                        HStack {
                            IntervalBar(mean: mean, low: stat.low, high: stat.high, maximum: maximum)
                            Text(number(mean)).monospacedDigit().bold()
                                .frame(minWidth: 70, alignment: .trailing)
                        }
                        Text(interval(stat)).font(.caption).foregroundStyle(.secondary)
                    } else {
                        Text("缺少有效样本").font(.caption).foregroundStyle(.secondary)
                    }
                    evidence(row)
                }.padding(.vertical, 3)
            }
            Divider()
            Text("色条表示均值，线段表示 95% 自助法置信区间，n 为有效重复次数。耗时越短越好，速度越高越好。请结合错误数和样本量判断差异。")
                .font(.caption).foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private func evidence(_ row: LabRow) -> some View {
        if metric == "generation_tps" && row.metrics[metric]?.mean != nil {
            let sources = row.generationSources
            let titles = ["server": "服务端计时", "native": "引擎原生计时",
                          "synthetic": "合成速度", "estimated": "按可见输出流估计"]
            let names = sources.sorted().map { titles[$0] ?? "来源未核实" }
            Text(names.isEmpty ? "来源未核实" : names.joined(separator: "、"))
                .font(.caption).foregroundStyle(sources.contains("estimated") ? Color.orange : Color.secondary)
        }
        if row.suite == "stress", let latency = row.latencyS {
            Text("单次耗时　P50 " + seconds(latency.p50) + "　P95 " + seconds(latency.p95))
                .font(.callout).monospacedDigit()
        }
        if let compare = row.comparison {
            if !compare.identicalWorkload {
                Text("两组任务不同，不能直接归因。").foregroundStyle(.orange)
            } else if let delta = compare.metrics[metric]?.percent {
                Text("较首个完整结果 " + compare.baseline + "　" + String(format: "%+.1f%%", delta))
                    .foregroundStyle(.secondary).font(.caption)
            }
        }
        if let count = row.unverified, count > 0 {
            Text("有 \(count) 个样本未验证。").foregroundStyle(.orange)
        }
        if let reason = row.reason, !reason.isEmpty {
            Text(reason).foregroundStyle(.orange).textSelection(.enabled)
        }
    }

    private var details: some View {
        Panel("测量明细", icon: "tablecells") {
            Text(report.run).font(.caption.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
            ForEach(rows.indices, id: \.self) { index in
                let row = rows[index]
                DisclosureGroup {
                    if let latency = row.latencyS {
                        Text("单次耗时　P50 " + seconds(latency.p50) + "　P95 " + seconds(latency.p95)
                             + "　n = " + String(latency.n))
                            .font(.callout).foregroundStyle(.secondary)
                    }
                    exceptions(row)
                    Grid(alignment: .leading, horizontalSpacing: 22, verticalSpacing: 9) {
                        ForEach(metrics, id: \.self) { key in
                            if let stat = row.metrics[key] {
                                GridRow {
                                    Text(metricTitle(key))
                                    Text(number(stat.mean)).monospacedDigit()
                                    Text(interval(stat)).foregroundStyle(.secondary)
                                }
                            }
                        }
                    }.frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 9)
                } label: {
                    HStack {
                        Text(row.model).lineLimit(1).truncationMode(.middle)
                        Spacer()
                        Text("样本 \(row.count) · 错误 \(row.errors)")
                    }
                }
            }
        }
    }

    @ViewBuilder private func exceptions(_ row: LabRow) -> some View {
        let issues = (row.samples ?? []).filter {
            ["error", "unverified", "fail"].contains($0.status ?? "")
        }
        if !issues.isEmpty {
            DisclosureGroup("异常与未通过样本 · " + String(issues.count)) {
                LazyVStack(alignment: .leading, spacing: 6) {
                    ForEach(issues.indices, id: \.self) { i in
                        let sample = issues[i]
                        let round = sample.repeat.map { "第 " + String($0) + " 轮" }
                        let parts = [sample.id, round, label(sample.status ?? ""), sample.reason]
                        Text(parts.compactMap { $0 }.joined(separator: " · ")).textSelection(.enabled)
                    }
                }
            }
        }
    }

    private func metricTitle(_ key: String) -> String {
        switch key {
        case "ttft_s": return "首段等待（秒）"
        case "generation_tps": return "生成速度（token/s）"
        case "throughput_tps": return "总吞吐（token/s）"
        case "total_s": return "整题耗时（秒）"
        case "prompt_tokens": return "输入 token"
        case "completion_tokens": return "生成 token"
        case "prompt_tps": return "后端输入速度（token/s）"
        case "input_tps": return "输入速度（token/s）"
        case "accuracy": return "正确率（0–1）"
        case "error_rate": return "错误率（0–1）"
        case "peak_memory": return "峰值内存（字节）"
        case "reasoning_tokens": return "思考 token"
        case "cache_hits": return "缓存命中 token"
        case "requests_s": return "每秒请求数"
        case "wall_s": return "并发批次耗时（秒）"
        default: return key
        }
    }

    private func interval(_ stat: LabStat) -> String {
        guard let low = stat.low, let high = stat.high else { return "n = \(stat.n) · 区间未测" }
        return "n = \(stat.n) · 95% 区间　\(number(low)) ～ \(number(high))"
    }

    private func number(_ value: Double?) -> String {
        guard let value else { return "—" }
        return value.formatted(.number.precision(.fractionLength(0...3)))
    }
}

private struct IntervalBar: View {
    let mean: Double
    let low, high: Double?
    let maximum: Double

    private func width(_ value: Double, _ size: CGFloat) -> CGFloat {
        size * CGFloat(max(0, min(1, value / maximum)))
    }

    var body: some View {
        GeometryReader { proxy in
            let size = proxy.size.width
            ZStack(alignment: .leading) {
                Capsule().fill(.secondary.opacity(0.12))
                Capsule().fill(.teal.opacity(0.65)).frame(width: width(mean, size))
                if let low, let high, high >= low {
                    let left = width(low, size)
                    let right = width(high, size)
                    Path { line in
                        line.move(to: CGPoint(x: left, y: 6))
                        line.addLine(to: CGPoint(x: right, y: 6))
                        for x in [left, right] {
                            line.move(to: CGPoint(x: x, y: 1))
                            line.addLine(to: CGPoint(x: x, y: 11))
                        }
                    }.stroke(.primary, lineWidth: 1.5)
                }
            }
        }.frame(height: 12).accessibilityHidden(true)
    }
}
