import AppKit
import BenchCore
import SwiftUI

@MainActor
struct ModelDropZone: View {
    @EnvironmentObject private var app: Workspace
    @State private var targeted = false

    var body: some View {
        Label(tr("拖入 GGUF 文件或 MLX 文件夹", "Drop GGUF files or MLX folders here"), systemImage: "arrow.down.doc")
            .font(.callout)
            .frame(maxWidth: .infinity).padding(10)
            .background(Color.teal.opacity(targeted ? 0.15 : 0.04), in: RoundedRectangle(cornerRadius: 9))
            .overlay(RoundedRectangle(cornerRadius: 9).stroke(Color.teal.opacity(0.5), style: StrokeStyle(dash: [5])))
            .dropDestination(for: URL.self) { urls, _ in add(urls) } isTargeted: { targeted = $0 }
    }

    private func add(_ urls: [URL]) -> Bool {
        guard !urls.isEmpty, urls.allSatisfy(\.isFileURL), !app.busy else { return false }
        let files = urls.allSatisfy { $0.pathExtension.lowercased() == "gguf" }
        let folders = urls.allSatisfy {
            (try? $0.resourceValues(forKeys: [.isDirectoryKey]).isDirectory) == true
        }
        guard files || folders else {
            app.notice = tr("请分开添加 GGUF 文件与 MLX 文件夹。", "Drop GGUF files and MLX folders separately.")
            return false
        }
        let backend = files ? LabBackend.gguf : .mlx
        guard app.labDraft.backend == backend || app.labDraft.backend == .demo || app.labDraft.models.isEmpty else {
            app.notice = tr("请先切换到匹配的模型入口。", "Switch to the matching backend before adding these models.")
            return false
        }
        if app.labDraft.backend != backend {
            app.labDraft.choose(backend)
            app.labDiscovered = []
        }
        for url in urls { app.labDraft.add(url.path) }
        return true
    }
}

@MainActor
struct LabQueueRow: View {
    @EnvironmentObject private var app: Workspace
    let name: String
    let index, total: Int

    var body: some View {
        HStack {
            Text("\(index + 1)").font(.caption.monospacedDigit().bold()).foregroundStyle(.teal).frame(width: 24)
            Image(systemName: "line.3.horizontal").foregroundStyle(.secondary)
                .draggable(name).accessibilityHidden(true)
                .help(tr("拖动到其他模型上方排序", "Drag before another model to reorder"))
            Text(name).lineLimit(1).truncationMode(.middle).help(name)
            Spacer()
            Picker(tr("优先级", "Priority"), selection: Binding(
                get: { app.labDraft.priority(name) }, set: { app.labDraft.prioritize(name, value: $0) }
            )) {
                Text(tr("优先", "High")).tag(1)
                Text(tr("普通", "Normal")).tag(0)
                Text(tr("稍后", "Later")).tag(-1)
            }.labelsHidden().fixedSize()
            actions
        }
        .dropDestination(for: String.self) { names, _ in
            guard let source = names.first, app.labDraft.models.contains(source) else { return false }
            app.labDraft.move(source, before: name)
            return true
        }
        .padding(8).background(.teal.opacity(0.065), in: RoundedRectangle(cornerRadius: 7))
        .accessibilityElement(children: .contain)
        .accessibilityLabel(name)
    }

    private var actions: some View {
        HStack {
            Button { app.readModelDetails(name) } label: {
                Label(tr("模型详情", "Model details"), systemImage: "info.circle")
            }.disabled(app.labDraft.endpointError != nil)
            FavoriteButton(name: name)
            Button { app.labDraft.shift(name, by: -1) } label: {
                Label(tr("上移", "Move up"), systemImage: "chevron.up")
            }.disabled(index == 0)
            Button { app.labDraft.shift(name, by: 1) } label: {
                Label(tr("下移", "Move down"), systemImage: "chevron.down")
            }.disabled(index == total - 1)
            Button { app.labDraft.removeModel(name) } label: {
                Label(tr("从队列移除", "Remove from queue"), systemImage: "minus.circle")
            }
        }.buttonStyle(.borderless).labelStyle(.iconOnly)
    }
}

extension Workspace {
    func sendQueueCommand(_ command: String) {
        guard running, page == .lab, let file = controlURL, ["pause", "resume", "skip"].contains(command),
              queueCommand == nil else { return }
        do {
            try Data(command.utf8).write(to: file, options: .atomic)
            queueCommand = command
        } catch { notice = error.localizedDescription }
    }

    func updatePowerActivity() {
        if let active = powerActivity {
            ProcessInfo.processInfo.endActivity(active)
            powerActivity = nil
        }
        if running {
            if UserDefaults.standard.bool(forKey: "preventRunSleep") {
                powerActivity = ProcessInfo.processInfo.beginActivity(options: .idleSystemSleepDisabled,
                                                                      reason: "LocalBench")
            }
        } else if UserDefaults.standard.bool(forKey: "wakeDisplay") {
            // One user-activity assertion, no permanent system settings or privileged commands.
            let process = Process()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/caffeinate")
            process.arguments = ["-u", "-t", "5"]
            do { try process.run() } catch { notice = error.localizedDescription }
        }
    }

    var powerArguments: [String] {
        let defaults = UserDefaults.standard
        let source = defaults.string(forKey: "benchmarkPower") ?? "auto"
        var args = ["--power-source", source]
        if defaults.bool(forKey: "usePeakBandwidth") {
            let peak = defaults.double(forKey: "peakBandwidth")
            if peak.isFinite && peak > 0 && peak <= 1_000_000 { args += ["--peak-gbps", String(peak)] }
        }
        if defaults.bool(forKey: "usePeakCompute") {
            let peak = defaults.double(forKey: "peakCompute")
            if peak.isFinite && peak > 0 && peak <= 1_000_000 { args += ["--peak-tflops", String(peak)] }
        }
        return args
    }
}

@MainActor
struct LabQueueControls: View {
    @EnvironmentObject private var app: Workspace
    @State private var confirm = false

    var body: some View {
        let paused = app.labLive.phase == "paused"
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Button {
                    app.sendQueueCommand(paused ? "resume" : "pause")
                } label: {
                    Label(paused ? tr("继续", "Resume") : tr("暂停", "Pause"),
                          systemImage: paused ? "play" : "pause")
                }.keyboardShortcut("p", modifiers: [.command, .option])
                Button(tr("跳过当前任务", "Skip current task")) { confirm = true }
            }.disabled(app.queueCommand != nil || app.labLive.stopping)
            if app.queueCommand != nil {
                Text(tr("等待当前请求结束…", "Waiting for the current request…"))
                    .font(.caption).foregroundStyle(.orange)
            } else if paused {
                Label(tr("已暂停", "Paused"), systemImage: "pause.circle.fill").foregroundStyle(.teal)
            }
        }
        .alert(tr("跳过当前任务？", "Skip the current task?"), isPresented: $confirm) {
            Button(tr("取消", "Cancel"), role: .cancel) {}
            Button(tr("跳过", "Skip")) { app.sendQueueCommand("skip") }
        } message: {
            Text(tr("将在下一个可中断位置继续队列。", "The queue advances at the next interruptible point."))
        }
    }
}

@MainActor
struct PowerPreferences: View {
    @AppStorage("preventRunSleep") private var preventSleep = false
    @AppStorage("wakeDisplay") private var wake = false
    @AppStorage("benchmarkPower") private var source = "auto"
    @AppStorage("usePeakBandwidth") private var calibrate = false
    @AppStorage("usePeakCompute") private var useCompute = false
    @AppStorage("peakCompute") private var compute = 0.0
    @AppStorage("peakBandwidth") private var bandwidth = 0.0

    var body: some View {
        Panel(tr("电源与带宽", "Power and bandwidth"), icon: "bolt") {
            Toggle(tr("测试期间防止空闲睡眠", "Prevent idle sleep during runs"), isOn: $preventSleep)
            Toggle(tr("测试结束后唤醒显示器", "Wake the display after a run"), isOn: $wake)
            Text(tr("合盖、手动睡眠和系统保护仍可能中断测试。", "Closing the lid, manual sleep and system safeguards may still interrupt a run."))
                .font(.caption).foregroundStyle(.secondary)
            Picker(tr("实验室电源来源", "Lab power source"), selection: $source) {
                Text(tr("自动", "Automatic")).tag("auto")
                Text(tr("电池", "Battery")).tag("battery")
                Text(tr("外接电源", "AC power")).tag("ac")
            }.fixedSize()
            HStack {
                Toggle(tr("指定峰值带宽", "Set peak bandwidth"), isOn: $calibrate)
                if calibrate {
                    TextField("GB/s", value: $bandwidth, format: .number)
                        .textFieldStyle(.roundedBorder).frame(width: 100)
                    Text("GB/s")
                }
            }
            HStack {
                Toggle(tr("指定峰值算力", "Set peak compute"), isOn: $useCompute)
                if useCompute {
                    TextField("TFLOPS", value: $compute, format: .number)
                        .textFieldStyle(.roundedBorder).frame(width: 100)
                    Text("TFLOPS")
                }
            }
            if (calibrate && !(bandwidth > 0 && bandwidth <= 1_000_000)) ||
                (useCompute && !(compute > 0 && compute <= 1_000_000)) {
                Text(tr("仅使用不超过 1,000,000 的正数。", "Only positive values up to 1,000,000 are used."))
                    .font(.caption).foregroundStyle(.orange)
            }
        }
    }
}

