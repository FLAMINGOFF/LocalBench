import BenchCore
import SwiftUI

/// The chart opens a frozen copy, so a moving telemetry window never changes the selected sample.
@MainActor
struct InspectableTrace: View {
    let title: String
    let x: [Double]
    let values: [Double?]
    let tint: Color
    var unit = ""
    var labels: [String]? = nil
    var markers = false
    @State private var captured: TraceSnapshot?

    var body: some View {
        Button {
            captured = TraceSnapshot(title: title, x: x, values: values, unit: unit, labels: labels, tint: tint)
        } label: {
            LabTrace(x: x, values: values, tint: tint, markers: markers)
                .contentShape(Rectangle())
                .overlay(alignment: .topTrailing) {
                    Image(systemName: "plus.magnifyingglass").font(.caption).foregroundStyle(.secondary)
                }
        }.buttonStyle(.plain)
        .disabled(x.isEmpty || values.count != x.count)
        .help(tr("点击放大并检查样本", "Zoom and inspect samples"))
        .accessibilityLabel(tr("放大曲线", "Enlarge chart"))
        .sheet(item: $captured) { data in TraceInspector(data: data) }
    }
}

private struct TraceSnapshot: Identifiable {
    let id = UUID()
    let title: String
    let x: [Double]
    let values: [Double?]
    let unit: String
    let labels: [String]?
    let tint: Color

    func label(at index: Int) -> String {
        if let labels, labels.indices.contains(index) { return labels[index] }
        return labValue(x[index], "s")
    }
}

@MainActor
private struct TraceInspector: View {
    let data: TraceSnapshot
    @Environment(\.dismiss) private var dismiss
    @State private var level = 1.0
    @State private var position = 0.5
    @State private var focus = 0

    private var window: Range<Int> {
        let total = data.x.count
        let count = min(total, max(2, Int(ceil(Double(total) / level))))
        let start = Int((Double(total - count) * position).rounded())
        return start..<(start + count)
    }

    private var index: Int { min(max(window.lowerBound, focus), window.upperBound - 1) }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text(data.title).font(.title2.bold())
                Spacer()
                Button(tr("重置", "Reset")) { level = 1; position = 0.5; focus = 0 }
                Button(tr("完成", "Done")) { dismiss() }.keyboardShortcut(.cancelAction)
            }
            inspection
            chart
            HStack {
                Text(data.label(at: window.lowerBound))
                Spacer()
                Text(data.label(at: window.upperBound - 1))
            }.font(.caption).foregroundStyle(.secondary)
            if data.x.count > 2 { controls }
            Text(tr("移动指针或拖动查看单个样本。曲线仅显示打开时的快照，间断处缺少读数。",
                    "Move the pointer or drag to inspect a sample. This snapshot is frozen. Gaps indicate missing readings."))
                .font(.caption).foregroundStyle(.secondary)
        }.monospacedDigit().padding(22).frame(width: 710)
    }

    private var inspection: some View {
        let values = data.values[window].compactMap { $0 }
        return HStack {
            Metric(tr("采样点", "Sample"), data.label(at: index))
            Metric(tr("当前读数", "Value"), labValue(data.values[index], data.unit))
            Metric(tr("最小", "Minimum"), labValue(values.min(), data.unit))
            Metric(tr("最大", "Maximum"), labValue(values.max(), data.unit))
        }
    }

    private var controls: some View {
        HStack {
            Text(tr("缩放", "Zoom"))
            Slider(value: $level, in: 1...min(32.0, Double(data.x.count) / 2))
            Text(labValue(level, "×", digits: 1))
            Text(tr("位置", "Position"))
            Slider(value: $position, in: 0...1).disabled(level == 1)
            Stepper(value: Binding(get: { index }, set: { focus = $0 }),
                    in: window.lowerBound...(window.upperBound - 1)) {
                Text("\(index + 1) / \(data.x.count)")
            }.fixedSize()
        }
    }

    private var chart: some View {
        let times = Array(data.x[window])
        let readings = Array(data.values[window])
        let first = times.min() ?? 0
        let end = times.max() ?? 0
        let amount = end > first ? (data.x[index] - first) / (end - first) : 0.5
        return GeometryReader { proxy in
            ZStack(alignment: .leading) {
                LabTrace(x: times, values: readings, tint: data.tint, markers: times.count < 50)
                Rectangle().fill(Color.primary.opacity(0.5)).frame(width: 1)
                    .offset(x: 4 + CGFloat(amount.isFinite ? amount : 0.5) * (proxy.size.width - 8))
            }
            .contentShape(Rectangle())
            .onContinuousHover { phase in
                if case .active(let point) = phase { inspect(point.x, width: proxy.size.width) }
            }
            .gesture(DragGesture(minimumDistance: 0).onChanged { event in
                inspect(event.location.x, width: proxy.size.width)
            })
        }.frame(height: 230)
    }

    private func inspect(_ x: CGFloat, width: CGFloat) {
        let times = data.x[window]
        guard let start = times.min(), let end = times.max() else { return }
        let value = start + Double((x - 4) / max(width - 8, 1)) * (end - start)
        var best = Double.infinity
        var next = index
        for i in window {
            let delta = abs(data.x[i] - value)
            if delta < best { best = delta; next = i }
        }
        if next != focus { focus = next }
    }
}
