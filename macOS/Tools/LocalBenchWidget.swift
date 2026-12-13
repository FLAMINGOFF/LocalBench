import Darwin
import SwiftUI
import WidgetKit

private struct Snapshot: TimelineEntry {
    let date: Date
    let used: Double?
    let total = Double(ProcessInfo.processInfo.physicalMemory) / 1_073_741_824
    let cores = ProcessInfo.processInfo.activeProcessorCount

    init(placeholder: Bool = false) {
        date = Date()
        var memory = vm_statistics64_data_t()
        var count = mach_msg_type_number_t(MemoryLayout<vm_statistics64_data_t>.stride / MemoryLayout<integer_t>.stride)
        let n = Int(count)
        let status = withUnsafeMutablePointer(to: &memory) {
            $0.withMemoryRebound(to: integer_t.self, capacity: n) {
                host_statistics64(mach_host_self(), HOST_VM_INFO64, $0, &count)
            }
        }
        // This is an OS-wide snapshot. Reclaimable pages and model capacity differ.
        let pages = UInt64(memory.active_count) + UInt64(memory.wire_count) + UInt64(memory.compressor_page_count)
        used = !placeholder && status == KERN_SUCCESS ? Double(pages) * Double(vm_kernel_page_size) / 1_073_741_824 : nil
    }
}

private struct MemoryProvider: TimelineProvider {
    func placeholder(in context: Context) -> Snapshot { Snapshot(placeholder: true) }
    func getSnapshot(in context: Context, completion: @escaping (Snapshot) -> Void) { completion(Snapshot()) }
    func getTimeline(in context: Context, completion: @escaping (Timeline<Snapshot>) -> Void) {
        let entry = Snapshot()
        completion(Timeline(entries: [entry], policy: .after(entry.date.addingTimeInterval(900))))
    }
}

private struct MemoryView: View {
    let entry: Snapshot
    @Environment(\.widgetFamily) private var family
    private var zh: Bool { Locale.preferredLanguages.first?.hasPrefix("zh") == true }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Label("LocalBench", systemImage: "cpu.fill").font(.headline)
                if family == .systemMedium {
                    Spacer()
                    Text("\(entry.cores) CPU").font(.caption.monospacedDigit())
                }
            }
            Spacer(minLength: 0)
            HStack(alignment: .firstTextBaseline, spacing: 4) {
                Text(entry.used.map { String(format: "%.1f", $0) } ?? "—")
                    .font(.system(size: 27, weight: .semibold, design: .rounded)).monospacedDigit()
                Text("/ \(Int(entry.total)) GiB").font(.caption).foregroundStyle(.secondary)
            }.minimumScaleFactor(0.7).lineLimit(1)
            if let used = entry.used {
                ProgressView(value: min(1, used / max(1, entry.total))).tint(.teal)
            }
            if family == .systemMedium {
                Text(zh ? "活跃、联动与压缩内存" : "Active, wired and compressed RAM").font(.caption)
            }
            HStack {
                Text(zh ? "内存快照" : "RAM sample")
                Spacer()
                Text(entry.date, style: .time)
            }.font(.caption2).foregroundStyle(.secondary)
        }
        .containerBackground(for: .widget) {
            LinearGradient(colors: [.teal.opacity(0.16), .gray.opacity(0.05)], startPoint: .topLeading, endPoint: .bottomTrailing)
        }
    }
}

@main
struct LocalBenchWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "com.flamingoff.LocalBench.memory", provider: MemoryProvider()) {
            MemoryView(entry: $0)
        }
        .configurationDisplayName("LocalBench")
        .description("Active, wired and compressed memory · 活跃、联动与压缩内存")
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}
