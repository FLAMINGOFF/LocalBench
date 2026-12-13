import AppKit
import BenchCore
import Darwin
import IOKit
import SwiftUI

/// Low overhead Mach and I/O Registry reads. One sampler serves the dashboard, panel and focus view.
private struct MacCounters {
    private var last: ProcessorTicks?

    mutating func sample() -> DashboardReading {
        let host = mach_host_self()
        defer { mach_port_deallocate(mach_task_self_, host) }
        let current = Self.ticks(host)
        let cpu = current?.utilization(since: last)
        last = current
        return DashboardReading(cpu: cpu, gpu: Self.gpu(), memory: Self.memory(host))
    }

    private static func ticks(_ host: host_t) -> ProcessorTicks? {
        var data = host_cpu_load_info_data_t()
        let capacity = MemoryLayout.size(ofValue: data) / MemoryLayout<integer_t>.size
        var count = mach_msg_type_number_t(capacity)
        let result = withUnsafeMutablePointer(to: &data) { pointer in
            pointer.withMemoryRebound(to: integer_t.self, capacity: capacity) {
                host_statistics(host, HOST_CPU_LOAD_INFO, $0, &count)
            }
        }
        guard result == KERN_SUCCESS else { return nil }
        let ticks = data.cpu_ticks
        return ProcessorTicks(work: UInt64(ticks.0) + UInt64(ticks.1) + UInt64(ticks.3), idle: UInt64(ticks.2))
    }

    private static func memory(_ host: host_t) -> Double? {
        var data = vm_statistics64_data_t()
        let capacity = MemoryLayout.size(ofValue: data) / MemoryLayout<integer_t>.size
        var count = mach_msg_type_number_t(capacity)
        let result = withUnsafeMutablePointer(to: &data) { pointer in
            pointer.withMemoryRebound(to: integer_t.self, capacity: capacity) {
                host_statistics64(host, HOST_VM_INFO64, $0, &count)
            }
        }
        let total = Double(ProcessInfo.processInfo.physicalMemory)
        guard result == KERN_SUCCESS, total > 0 else { return nil }
        let pages = Double(data.active_count) + Double(data.wire_count) + Double(data.compressor_page_count)
        return 100 * pages * Double(vm_kernel_page_size) / total
    }

    private static func gpu() -> Double? {
        for name in ["IOAccelerator", "AGXAccelerator"] {
            var iterator: io_iterator_t = 0
            guard IOServiceGetMatchingServices(kIOMainPortDefault, IOServiceMatching(name), &iterator) == KERN_SUCCESS
            else { continue }
            defer { IOObjectRelease(iterator) }
            var rates = [Double]()
            while true {
                let service = IOIteratorNext(iterator)
                if service == 0 { break }
                defer { IOObjectRelease(service) }
                let value = IORegistryEntryCreateCFProperty(service, "PerformanceStatistics" as CFString,
                                                           kCFAllocatorDefault, 0)?.takeRetainedValue()
                if let counters = value as? [String: Any],
                   let number = counters["Device Utilization %"] as? NSNumber {
                    rates.append(number.doubleValue)
                }
            }
            if rates.count == 1 { return rates[0] }
        }
        return nil
    }
}

@MainActor
final class DashboardMonitor: ObservableObject {
    @Published private(set) var samples = [DashboardReading]()
    private var owners = Set<UUID>()
    private var polling: Task<Void, Never>?
    private var frozen = false

    /// Fixed data for offscreen gallery renders. Never mix a fixture with live readings.
    func setFixture(_ readings: [DashboardReading]) {
        polling?.cancel()
        frozen = true
        samples = readings
    }

    func attach(_ id: UUID) {
        owners.insert(id)
        guard !frozen, polling == nil else { return }
        polling = Task.detached(priority: .utility) { [weak self] in
            var counters = MacCounters()
            while !Task.isCancelled {
                let reading = counters.sample()
                if Task.isCancelled { return }
                await self?.receive(reading)
                do { try await Task.sleep(nanoseconds: 2_000_000_000) }
                catch { return }
            }
        }
    }

    private func receive(_ sample: DashboardReading) {
        guard !frozen, !owners.isEmpty else { return }
        samples = Array((samples + [sample]).suffix(30))
    }

    func detach(_ id: UUID) {
        owners.remove(id)
        if owners.isEmpty && !frozen {
            polling?.cancel()
            polling = nil
            samples = []
        }
    }
}

@MainActor
struct DeviceMeters: View {
    @ObservedObject var monitor: DashboardMonitor
    var compact = false
    @State private var observer = UUID()

    var body: some View {
        HStack(spacing: compact ? 8 : 14) {
            tile("CPU", \.cpu, Color(red: 0.04, green: 0.66, blue: 0.59))
            tile("GPU", \.gpu, Color(red: 0.29, green: 0.54, blue: 0.99))
            tile(tr("内存", "Memory"), \.memory, Color(red: 0.60, green: 0.45, blue: 0.94))
                .help(quickText("活跃、锁定和压缩页估算占比", "Estimated share of active, wired and compressed pages",
                                "アクティブ、固定、圧縮ページの推定比率", "활성, 고정 및 압축 페이지의 예상 비율"))
        }
        .onAppear { monitor.attach(observer) }
        .onDisappear { monitor.detach(observer) }
    }

    private func tile(_ title: String, _ key: KeyPath<DashboardReading, Double?>, _ color: Color) -> some View {
        let points = monitor.samples.map { $0[keyPath: key] }
        let current = points.last.flatMap { $0 }
        let value = current.map { String(format: "%.0f%%", $0) } ?? "—"
        return VStack(alignment: .leading, spacing: compact ? 4 : 9) {
            HStack {
                Circle().fill(color).frame(width: compact ? 6 : 8, height: compact ? 6 : 8)
                Text(title).font(compact ? .caption : .headline)
                Spacer(minLength: 0)
                if !compact { Text(value).font(.system(size: 22, weight: .semibold, design: .rounded)).monospacedDigit() }
            }.padding(.horizontal, compact ? 6 : 14)
            if compact {
                Text(value).font(.title3.bold()).monospacedDigit().padding(.leading, 6)
            }
            MeterTrace(samples: points, tint: color).frame(height: compact ? 20 : 38)
        }
        .frame(maxWidth: .infinity).padding(.top, compact ? 7 : 12)
        .background(Color(nsColor: .controlBackgroundColor).opacity(compact ? 0.52 : 0.97))
        .clipShape(RoundedRectangle(cornerRadius: compact ? 9 : 14))
        .overlay(RoundedRectangle(cornerRadius: compact ? 9 : 14).stroke(.primary.opacity(0.07)))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(title)
        .accessibilityValue(current == nil ? tr("暂无数据", "No data") : value)
    }
}

private struct MeterTrace: View {
    let samples: [Double?]
    let tint: Color

    var body: some View {
        Canvas { context, size in
            let step = size.width / 29
            for i in [1, 2, 3] {
                let y = size.height * CGFloat(i) / 4
                var path = Path()
                path.move(to: CGPoint(x: 0, y: y))
                path.addLine(to: CGPoint(x: size.width, y: y))
                context.stroke(path, with: .color(.secondary.opacity(0.14)),
                               style: StrokeStyle(lineWidth: 0.7, dash: [3, 4]))
            }
            var previous: CGPoint?
            for (offset, value) in samples.enumerated() {
                guard let value else { previous = nil; continue }
                let x = step * CGFloat(30 - samples.count + offset)
                let point = CGPoint(x: x, y: 2 + (size.height - 5) * (1 - CGFloat(value / 100)))
                if let previous {
                    var line = Path()
                    line.move(to: previous)
                    line.addLine(to: point)
                    var fill = line
                    fill.addLine(to: CGPoint(x: point.x, y: size.height))
                    fill.addLine(to: CGPoint(x: previous.x, y: size.height))
                    fill.closeSubpath()
                    context.fill(fill, with: .linearGradient(Gradient(colors: [tint.opacity(0.42), tint.opacity(0.05)]),
                                                              startPoint: .zero, endPoint: CGPoint(x: 0, y: size.height)))
                    context.stroke(line, with: .color(tint), style: StrokeStyle(lineWidth: 1.8, lineCap: .round))
                } else {
                    let mark = CGRect(x: max(0, x - 4), y: point.y - 2, width: 4, height: 4)
                    context.fill(Path(ellipseIn: mark), with: .color(tint))
                }
                previous = point
            }
        }
    }
}
