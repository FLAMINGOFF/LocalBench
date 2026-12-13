import AppKit
import BenchCore
import SwiftUI

extension Workspace {
    var checkupPhase: String {
        guard let event = checkupEvent, let phase = event.phase else { return tr("准备中", "Preparing") }
        var name = checkLabel(phase)
        if let context = event.context { name += " · \(context / 1024)K" }
        if let model = event.model { name += " · " + model }
        return name
    }

    func refreshDashboard() async {
        do {
            let records = try await cli.query([DashboardRecord].self, at: executable, args: ["checkup-history"])
            dashboardRecords = records
            let latest = records.first { item in
                item.status == "completed" && (device?.chip == nil || item.chip == device?.chip)
            }
            guard let latest else { dashboardLatest = nil; return }
            if dashboardLatest?.run != latest.run {
                dashboardLatest = try await cli.query(CheckupReport.self, at: executable,
                                                      args: ["checkup-show", latest.run])
            }
        } catch {
            dashboardLatest = nil
            dashboardRecords = []
            if notice == nil { notice = error.localizedDescription }
        }
    }

    func openCheckup(_ run: String) {
        perform { [self] in
            checkupSelection = try await cli.query(CheckupReport.self, at: executable, args: ["checkup-show", run])
            quickHardware = false
            page = .hardware
        }
    }

    func launchCheckup(_ arguments: [String], quick: Bool = false) {
        perform { [self] in
            cancelSleep()
            quickHardware = quick
            page = .hardware
            checkupSelection = nil
            checkupEvent = nil
            running = true
            if quick { focusRun = true }
            defer { running = false }
            var runID: String?
            try await cli.invoke(executable, args: arguments) { [self] event in
                if let id = event.run { runID = id }
                if event.phase != nil { checkupEvent = event }
            }
            guard let id = runID else { throw CLIError(tr("体检未返回编号", "Missing checkup ID")) }
            let result = try await cli.query(CheckupReport.self, at: executable, args: ["checkup-show", id])
            checkupSelection = result
            if result.status == "completed" { dashboardLatest = result }
            notifyCompletion(status: result.status)
            await refreshDashboard()
        }
    }

    func runQuickHardware() {
        launchCheckup(["checkup", "--hardware-only", "--mode", "quick", "--events"], quick: true)
    }

    func showFloatingPanel() {
        guard floatingPanel == nil else { floatingPanel?.orderFrontRegardless(); return }
        let rect = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1280, height: 800)
        let frame = NSRect(x: rect.maxX - 335, y: rect.maxY - 240, width: 315, height: 212)
        let panel = NSPanel(contentRect: frame, styleMask: [.nonactivatingPanel, .borderless],
                            backing: .buffered, defer: false)
        panel.level = .floating
        panel.hidesOnDeactivate = false
        panel.isMovableByWindowBackground = true
        panel.isReleasedWhenClosed = false
        panel.backgroundColor = .clear
        panel.isOpaque = false
        panel.hasShadow = true
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        panel.title = quickText("本机监视器", "Device monitor", "デバイスモニター", "기기 모니터")
        panel.contentView = NSHostingView(rootView: FloatingMonitor().environmentObject(self))
        panel.setFrameAutosaveName("LocalBenchMonitor")
        panel.orderFrontRegardless()
        floatingPanel = panel
        floating = true
    }

    func closeFloatingPanel() {
        floatingPanel?.close()
        floatingPanel?.contentView = nil
        floatingPanel = nil
        floating = false
    }

    func toggleMonitor() {
        if floating { closeFloatingPanel() } else { showFloatingPanel() }
    }

    func toggleProgressScreen() {
        guard let window = NSApp.mainWindow, !(window is NSPanel) else { return }
        if window.styleMask.contains(.fullScreen) {
            progressWindow = nil
        } else {
            progressWindow = window
        }
        window.toggleFullScreen(nil)
    }

    func closeProgressView() {
        focusRun = false
        if let window = progressWindow, window.styleMask.contains(.fullScreen) {
            window.toggleFullScreen(nil)
        }
        progressWindow = nil
    }

    var currentTask: String {
        switch page {
        case .hardware: return checkupPhase
        case .lab: return labLive.suite.isEmpty ? tr("准备中", "Preparing") : labTitle(labLive.suite)
        default: return label(live.phase.isEmpty ? live.lastEvent : live.phase)
        }
    }

    var runProgress: (Int, Int)? {
        let done: Int?
        let count: Int?
        switch page {
        case .hardware: done = checkupEvent?.completed; count = checkupEvent?.total
        case .lab: done = labLive.completed; count = labLive.total
        default: done = live.completed; count = live.total
        }
        guard let done, let count, count > 0 else { return nil }
        return (max(0, min(done, count)), count)
    }
}

@MainActor
struct FloatingMonitor: View {
    @EnvironmentObject private var app: Workspace
    @AppStorage("appearance") private var appearance = "system"
    @AppStorage("liveMonitor") private var live = true

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Image(systemName: "waveform.path.ecg").foregroundStyle(.teal)
                Text("LocalBench").font(.headline)
                Spacer()
                Text(app.device?.chip ?? "Mac").font(.caption).foregroundStyle(.secondary).lineLimit(1)
                Button { app.closeFloatingPanel() } label: {
                    Label(tr("关闭", "Close"), systemImage: "xmark.circle.fill").labelStyle(.iconOnly)
                }.buttonStyle(.plain).foregroundStyle(.secondary)
            }
            if live {
                DeviceMeters(monitor: app.dashboardMonitor, compact: true)
            } else {
                Text(quickText("已停用实时监测", "Monitoring off", "監視オフ", "모니터링 꺼짐"))
            }
            if app.running {
                HStack {
                    Text(app.currentTask).lineLimit(1)
                    Spacer()
                    if let (done, total) = app.runProgress { Text("\(done) / \(total)").monospacedDigit() }
                }
                if let (done, total) = app.runProgress { ProgressView(value: Double(done), total: Double(total)) }
                else { ProgressView().progressViewStyle(.linear) }
            } else if let latest = app.dashboardLatest, let score = DashboardScore(latest) {
                HStack {
                    Text(score.title).font(.caption)
                    Spacer()
                    Text(String(format: "%.1f / 100", score.value)).bold().monospacedDigit()
                }
            } else {
                Text(quickText("尚无体检记录", "No checkups yet", "診断履歴なし", "진단 기록 없음")).foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
        }
        .padding(15).frame(width: 315, height: 212, alignment: .topLeading)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 18))
        .overlay(RoundedRectangle(cornerRadius: 18).stroke(.primary.opacity(0.12)))
        .preferredColorScheme(dashboardScheme(appearance))
        .tint(.teal)
    }
}

func dashboardScheme(_ appearance: String) -> ColorScheme? {
    switch appearance {
    case "dark": return .dark
    case "light": return .light
    default: return nil
    }
}

extension DashboardScore {
    var title: String {
        switch kind {
        case .overall: return quickText("综合得分", "Overall score", "総合スコア", "종합 점수")
        case .hardware: return tr("硬件总分", "Hardware score")
        case .model: return tr("模型能力分", "Model capability")
        case .component(let name):
            let axis = name == "memory" ? tr("内存与带宽", "Memory and bandwidth") : checkLabel(name)
            return axis + quickText(" 单项分", " subscore", " 項目別", " 항목 점수")
        }
    }
}
