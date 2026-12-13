import BenchCore
import SwiftUI

private let seriesColors: [Color] = [.teal, .indigo, .orange, .pink, .blue, .purple]

func labValue(_ value: Double?, _ unit: String = "", digits: Int = 2) -> String {
    guard let value, value.isFinite else { return "—" }
    return String(format: "%.*f", digits, value) + (unit.isEmpty ? "" : " " + unit)
}

/// Draw disconnected segments when the sensor failed to return a sample.
struct LabTrace: View {
    let x: [Double]
    let values: [Double?]
    let tint: Color
    var markers = false

    var body: some View {
        Canvas { context, size in
            let valid = values.compactMap { $0 }.filter(\.isFinite)
            guard x.count == values.count, let first = x.min(), let last = x.max(),
                  let lo = valid.min(), let hi = valid.max() else { return }
            let rect = CGRect(origin: .zero, size: size).insetBy(dx: 4, dy: 5)
            var grid = Path()
            for t in [0.0, 0.5, 1.0] {
                let y = rect.minY + rect.height * CGFloat(t)
                grid.move(to: CGPoint(x: rect.minX, y: y))
                grid.addLine(to: CGPoint(x: rect.maxX, y: y))
            }
            context.stroke(grid, with: .color(.secondary.opacity(0.18)), lineWidth: 1)
            var line = Path()
            var tail: CGPoint?
            var connected = false
            for (i, value) in values.enumerated() {
                guard let value, value.isFinite else { connected = false; continue }
                let horizontal = last > first ? (x[i] - first) / (last - first) : 0.5
                let vertical = hi > lo ? (value - lo) / (hi - lo) : 0.5
                let point = CGPoint(x: rect.minX + rect.width * CGFloat(horizontal),
                                    y: rect.maxY - rect.height * CGFloat(vertical))
                guard point.x.isFinite, point.y.isFinite else { connected = false; continue }
                if connected { line.addLine(to: point) } else { line.move(to: point) }
                if markers || !connected {
                    context.fill(Path(ellipseIn: CGRect(x: point.x - 3, y: point.y - 3, width: 6, height: 6)),
                                 with: .color(tint))
                }
                connected = true
                tail = point
            }
            context.stroke(line, with: .color(tint), style: StrokeStyle(lineWidth: 2, lineJoin: .round))
            if let point = tail {
                context.fill(Path(ellipseIn: CGRect(x: point.x - 3, y: point.y - 3, width: 6, height: 6)),
                             with: .color(tint))
            }
        }
    }
}

@MainActor
struct LabTelemetryView: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        TelemetryPanel(samples: app.labLive.telemetry, live: true)
    }
}

@MainActor
private struct TelemetryPanel: View {
    let samples: [LabTelemetrySample]
    var live = false
    var summary: LabTelemetrySummary? = nil

    var body: some View {
        Panel(live ? tr("实时监控", "Live telemetry") : tr("设备监控", "Device telemetry"),
              icon: "waveform.path.ecg") {
            if samples.isEmpty {
                Text(tr("等待设备样本…", "Waiting for device samples…")).foregroundStyle(.secondary)
            } else {
                HStack {
                    Text(labValue(samples.first?.elapsedS, "s", digits: 1) + " – "
                         + labValue(samples.last?.elapsedS, "s", digits: 1))
                    Spacer()
                    if samples.last?.throttled == true || summary?.throttled == true {
                        Label(tr("检测到降频", "Throttling detected"), systemImage: "thermometer.high")
                            .foregroundStyle(.orange)
                    }
                    if let state = summary?.thermalState ?? samples.last?.thermalState {
                        Text(tr("热状态", "Thermal") + " · " + state)
                    }
                    Text("n = \(samples.count)")
                }.font(.callout).monospacedDigit()
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 182), spacing: 14)], spacing: 14) {
                    ForEach(LabSignal.allCases, id: \.rawValue) { signal in
                        if (signal != .meter && signal != .experts) || samples.contains(where: { signal.value($0) != nil }) {
                            SignalTile(signal: signal, samples: samples)
                        }
                    }
                }
                if let summary {
                    HStack(spacing: 12) {
                        Metric(tr("能耗", "Energy"), labValue(summary.energyJ, "J"))
                        Metric(tr("每 token 能耗", "Per token"), labValue(summary.joulesPerToken, "J/token", digits: 3))
                        Metric(tr("功耗覆盖率", "Power coverage"), labValue(summary.energyCoveragePct, "%", digits: 1))
                    }
                }
                if let notes = summary?.limitations ?? samples.last?.limitations, !notes.isEmpty {
                    DisclosureGroup(tr("读数限制", "Sensor limitations")) {
                        Text(notes.joined(separator: "\n")).font(.caption).foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
                    }
                    .font(.caption)
                }
                Text(tr("曲线按各自的测量范围缩放。破折号表示缺少读数。功耗与内存可能包含其他进程。",
                        "Each trace uses its own observed range. Dashes mark missing readings. Other processes may contribute to power and memory."))
                    .foregroundStyle(.secondary).font(.caption)
            }
        }
    }
}

@MainActor
private struct SignalTile: View {
    let signal: LabSignal
    let samples: [LabTelemetrySample]

    var body: some View {
        let values = samples.map { signal.value($0) }
        let known = values.compactMap { $0 }
        let times = samples.enumerated().map { $0.element.elapsedS ?? Double($0.offset) }
        let tint = seriesColors[(LabSignal.allCases.firstIndex(of: signal) ?? 0) % seriesColors.count]
        VStack(alignment: .leading, spacing: 6) {
            Text(signal.title).font(.caption.bold()).foregroundStyle(.secondary)
            Text(labValue(values.last ?? nil, signal.unit, digits: 1))
                .font(.system(.title3, design: .rounded).weight(.semibold))
            InspectableTrace(title: signal.title, x: times, values: values, tint: tint, unit: signal.unit)
                .frame(height: 45)
            if known.isEmpty {
                Text(tr("暂无读数", "No readings")).font(.caption).foregroundStyle(.secondary)
            } else {
                Text(labValue(known.min(), digits: 1) + " – " + labValue(known.max(), signal.unit, digits: 1))
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        .monospacedDigit().frame(maxWidth: .infinity, alignment: .leading).padding(12)
        .background(tint.opacity(0.07), in: RoundedRectangle(cornerRadius: 10))
        .help(samples.last?.sources?[signal.rawValue] ?? signal.title)
        .accessibilityElement(children: .combine)
    }
}

@MainActor
struct LabCharts: View {
    let report: LabReport
    @State private var selected = [String]()
    @State private var telemetryRow = 0
    @State private var soakRound = 0

    private var monitored: [LabRow] {
        report.rows.filter { !($0.telemetry?.samples ?? []).isEmpty || !($0.timeline ?? []).isEmpty }
    }

    var body: some View {
        let models = report.chartModels
        let displayed = selected.isEmpty ? Array(models.prefix(4)) : selected
        let rows = monitored
        if models.count > 1 {
            Panel(tr("多模型雷达图", "Model radar"), icon: "hexagon") {
                if models.count > 2 {
                    Menu(tr("选择模型，最多六个", "Choose up to six models")) {
                        ForEach(models, id: \.self) { model in
                            Toggle(model, isOn: Binding(get: { displayed.contains(model) }, set: { checked in
                                selected = displayed.filter { $0 != model }
                                if checked { selected.append(model) }
                            }))
                            .disabled(!displayed.contains(model) && displayed.count >= 6)
                        }
                    }.fixedSize()
                }
                RadarPlot(radar: LabRadar(report: report, models: displayed))
            }
        }
        if let curves = report.curves, !curves.isEmpty {
            SweepPanel(curves: curves)
        }
        if !rows.isEmpty {
            let index = rows.indices.contains(telemetryRow) ? telemetryRow : 0
            let row = rows[index]
            if rows.count > 1 {
                Picker(tr("测量记录", "Measurement"), selection: $telemetryRow) {
                    ForEach(rows.indices, id: \.self) { i in
                        Text(rows[i].model + " · " + labTitle(rows[i].suite)).tag(i)
                    }
                }
            }
            if let summary = row.telemetry, let samples = summary.samples, !samples.isEmpty {
                TelemetryPanel(samples: samples, summary: summary)
            }
            if let timeline = row.timeline, !timeline.isEmpty {
                Panel(tr("持续运行速度", "Sustained generation"), icon: "timer") {
                    let rounds = Set(timeline.map { $0.repeat ?? 0 }).sorted()
                    let current = rounds.contains(soakRound) ? soakRound : (rounds.first ?? 0)
                    if rounds.count > 1 {
                        Picker(tr("轮次", "Round"), selection: Binding(get: { current }, set: { soakRound = $0 })) {
                            ForEach(rounds, id: \.self) { number in Text(String(number)).tag(number) }
                        }
                    }
                    let entries = timeline.filter { ($0.repeat ?? 0) == current }
                    let speeds = entries.map(\.generationTps)
                    let times = entries.map { $0.elapsedS ?? 0 }
                    InspectableTrace(title: tr("持续运行速度", "Sustained generation"),
                                     x: times, values: speeds, tint: .teal, unit: "token/s")
                        .frame(height: 130)
                    HStack {
                        Text(labValue(times.first, "s") + " – " + labValue(times.last, "s"))
                        Spacer()
                        Text(labValue(speeds.compactMap { $0 }.min()) + " – "
                             + labValue(speeds.compactMap { $0 }.max(), "token/s"))
                        if let decline = row.metrics["decline_pct"]?.mean {
                            Text(tr("各轮平均降速 ", "Mean slowdown ") + labValue(decline, "%"))
                        }
                    }.font(.callout).foregroundStyle(.secondary)
                }
            }
        } else if let summary = report.telemetry, let samples = summary.samples {
            TelemetryPanel(samples: samples, summary: summary)
        }
    }
}

@MainActor
struct RadarPlot: View {
    let radar: LabRadar

    var body: some View {
        if radar.axes.count >= 3, radar.models.count >= 2 {
            HStack(spacing: 20) {
                Canvas { context, size in
                    let center = CGPoint(x: size.width / 2, y: size.height / 2)
                    let radius = min(size.width / 2 - 60, size.height / 2 - 32)
                    let count = radar.axes.count
                    func point(_ i: Int, _ factor: Double) -> CGPoint {
                        let angle = Double(i) * 2 * Double.pi / Double(count) - Double.pi / 2
                        return CGPoint(x: center.x + CGFloat(cos(angle) * factor) * radius,
                                       y: center.y + CGFloat(sin(angle) * factor) * radius)
                    }
                    func shape(_ values: [Double]) -> Path {
                        var path = Path()
                        path.move(to: point(0, values[0]))
                        for i in 1..<count { path.addLine(to: point(i, values[i])) }
                        path.closeSubpath()
                        return path
                    }
                    for scale in [0.25, 0.5, 0.75, 1.0] {
                        let ring = shape(Array(repeating: scale, count: count))
                        context.stroke(ring, with: .color(.secondary.opacity(0.28)), lineWidth: 1)
                    }
                    for i in 0..<count {
                        let label = count > 10 ? String(i + 1) : String(radar.axes[i].prefix(16))
                        context.draw(Text(label).font(.caption), at: point(i, 1.13), anchor: .center)
                    }
                    for (i, profile) in radar.profiles.enumerated() {
                        let color = seriesColors[i % seriesColors.count]
                        context.fill(shape(profile), with: .color(color.opacity(0.10)))
                        context.stroke(shape(profile), with: .color(color), lineWidth: 2)
                    }
                }.frame(minWidth: 340, maxWidth: .infinity, minHeight: 300, maxHeight: 300)
                VStack(alignment: .leading, spacing: 12) {
                    ForEach(radar.models.indices, id: \.self) { i in
                        HStack {
                            Circle().fill(seriesColors[i % seriesColors.count]).frame(width: 9, height: 9)
                            Text(radar.models[i]).lineLimit(2).truncationMode(.middle)
                        }
                    }
                }.frame(minWidth: 120, maxWidth: 230, alignment: .leading)
            }
            if radar.axes.count > 10 {
                Text(radar.axes.enumerated().map { "\($0.offset + 1) \($0.element)" }.joined(separator: " · "))
                    .font(.caption)
            }
            Text(tr("只比较完整且任务一致的结果。外圈表示通过率 100% 或本组最佳性能。耗时按最短耗时与当前耗时之比表示。",
                    "Only complete, matched tasks appear. The outer ring marks 100% accuracy or the best selected performance. Latencies use the fastest time divided by each time."))
                .foregroundStyle(.secondary).font(.caption)
        } else {
            Text(tr("雷达图需要至少两个模型、三个可比指标。缺失读数不会按零分处理。",
                    "Select at least two models with three comparable metrics. Missing data stays unscored."))
                .foregroundStyle(.secondary)
        }
    }
}

@MainActor
private struct SweepPanel: View {
    let curves: [LabSweepCurve]
    @State private var selection = 0

    var body: some View {
        let curve = curves[curves.indices.contains(selection) ? selection : 0]
        Panel(tr("参数曲线", "Parameter sweeps"), icon: "chart.xyaxis.line") {
            Picker(tr("参数", "Series"), selection: $selection) {
                ForEach(curves.indices, id: \.self) { i in
                    Text([curves[i].model, labTitle(curves[i].suite), curves[i].title].joined(separator: " · ")).tag(i)
                }
            }
            HStack {
                Text(labMetricTitle(curve.metric)).font(.headline)
                Spacer()
                if let optimal = curve.optimal {
                    Text(tr("最高吞吐并发", "Peak throughput concurrency") + " " + String(optimal))
                }
                if let knee = curve.knee {
                    Text(tr("建议并发数 ", "Suggested concurrency ") + String(knee))
                        .foregroundStyle(.teal).bold()
                }
            }
            let xs = curve.points.indices.map { Double($0) }
            InspectableTrace(title: labMetricTitle(curve.metric), x: xs, values: curve.points.map(\.y),
                             tint: .teal, labels: curve.points.map(\.label), markers: true)
                .frame(height: 135)
            ScrollView(.horizontal) {
                HStack(spacing: 12) {
                    ForEach(curve.points.indices, id: \.self) { i in
                        let item = curve.points[i]
                        VStack(alignment: .leading, spacing: 4) {
                            Text(item.label).font(.caption.bold())
                            Text(labValue(item.y)).font(.headline)
                            Text("TTFT " + labValue(item.ttftS, "s", digits: 3))
                            Text("P95 " + labValue(item.p95S, "s", digits: 3))
                            Text(tr("错误 ", "Errors ") + labValue(item.errorRate.map { $0 * 100 }, "%"))
                        }
                        .font(.caption).monospacedDigit().padding(10)
                        .background(.secondary.opacity(0.08), in: RoundedRectangle(cornerRadius: 9))
                    }
                }
            }
            Text(tr("按上方参数点顺序等距绘制。建议并发为无错误档位中，吞吐达到最高值 90% 的最小并发数。",
                    "Equal spacing follows the order shown. Suggested concurrency is the lowest error-free setting reaching 90% of peak error-free throughput."))
                .font(.caption).foregroundStyle(.secondary)
        }
    }
}
