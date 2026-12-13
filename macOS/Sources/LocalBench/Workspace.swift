import AppKit
import BenchCore
import SwiftUI

enum Page: Hashable {
    case home, hardware, preferences, plan, progress, report(String), lab, toolbox
}

struct LiveRun {
    var run = ""
    var lastEvent = ""
    var phase = ""
    var side = ""
    var question = ""
    var status = ""
    var pressure = ""
    var reason = ""
    var inputTokens: Int?
    var context: Int?
    var available: Double?
    var completed = 0
    var total: Int?
    var eta: Date?
    var grace: Date?
    var lastUpdate: Date?
    var end: Date?
    var soakEnd: Date?
    var synthetic = false

    mutating func receive(_ event: Event) {
        let now = Date()
        if let id = event.run { run = id }
        if let name = event.event { lastEvent = name }
        if let flag = event.synthetic { synthetic = flag }
        if event.event == "soak_start", let planned = event.plannedS {
            soakEnd = now.addingTimeInterval(planned)
        } else if event.event == "soak_end" || event.event == "session_end" {
            soakEnd = nil
        }
        if let value = event.config { side = value }
        if let value = event.phase { phase = value }
        if let value = event.case, value != question {
            question = value
            inputTokens = nil
        }
        if let value = event.status { status = value }
        if let value = event.pressure { pressure = value }
        if let value = event.reason { reason = value }
        if event.event == "dispatch" { reason = "" }
        if let value = event.inputTokens { inputTokens = value }
        if let value = event.context { context = value }
        if let value = event.available { available = value }
        if let value = event.completed { completed = value }
        if let value = event.total { total = value }
        if let value = event.remainingSeconds { eta = now.addingTimeInterval(value) }
        if let value = event.graceSeconds { grace = now.addingTimeInterval(value) }
        lastUpdate = now
    }
}

@MainActor
final class Workspace: NSObject, ObservableObject, NSApplicationDelegate {
    let cli = CLI()
    private(set) var quitting = false
    private var planFile: URL?

    @Published private(set) var selection = CLISelection.resolve(
        selectedPath: UserDefaults.standard.string(forKey: "cliPath")
    )
    var executable: String { selection.path }
    var cliLabel: String {
        switch selection.source {
        case .bundled: return tr("使用内置命令行", "Bundled CLI")
        case .selected: return tr("使用自选命令行", "Custom CLI")
        case .searchPath: return tr("使用系统命令行", "System CLI")
        case .missing: return tr("选择命令行", "Choose CLI")
        }
    }

    let dashboardMonitor = DashboardMonitor()
    var floatingPanel: NSPanel?
    var progressWindow: NSWindow?
    @Published var floating = false
    @Published var focusRun = false
    @Published var runStarted = Date()
    @Published var device: Device?
    @Published var dashboardRecords = [DashboardRecord]()
    @Published var dashboardLatest: CheckupReport?
    @Published var checkupSelection: CheckupReport?
    @Published var checkupEvent: Event?
    @Published var certificate: LocalCertificate?
    @Published var showCertificate = false
    var pendingVerification: String?
    @Published var quickHardware = false
    @Published var models: [Model] = []
    @Published var history: [HistoryItem] = []
    @Published var page = Page.home
    @Published var showPalette = false
    @Published var toolbox = ToolboxTab.advisor
    @Published var retainCases = false
    @Published var sweOutput: URL?
    @Published var sweSummary: SWEStats?
    @Published var taskEditor = false
    @Published var queueCommand: String?
    var controlURL: URL?
    var powerActivity: NSObjectProtocol?
    @Published var language = UserDefaults.standard.string(forKey: "appLanguage") ?? "zh" {
        didSet {
            UserDefaults.standard.set(language, forKey: "appLanguage")
            guard language != oldValue, !busy else { return }
            versionMessage = nil
            notificationMessage = nil
            perform { [self] in
                await fetchInsights()
                if case .report(let run) = page { try await readReport(run) }
            }
        }
    }
    @Published var insights: Insights?
    @Published var insightsError: String?
    @Published var discovered: [Discovery] = []
    @Published var library = PersonalLibrary.load() {
        didSet { library.save() }
    }
    @Published var showGuide = !UserDefaults.standard.bool(forKey: "guideViewed")
    @Published var update: PublishedVersion?
    @Published var checkingVersion = false
    @Published var versionMessage: String?
    @Published var notificationMessage: String?
    @Published var labTab = LabTab.setup
    @Published var labDraft = LabDraft() {
        didSet {
            if labDraft != oldValue {
                labPlan = nil
                if !labDraft.canExportPatches { sweOutput = nil }
            }
        }
    }
    @Published var labPlan: LabPlan?
    @Published var labModelInfo: LabModelInfo?
    @Published var labCombined = false
    @Published var sleepAfterRun = false
    @Published var sleepDeadline: Date?
    var sleepTask: Task<Void, Never>?
    @Published var diagnosticsPath: URL?
    @Published var diagnosticsMessage: String?
    @Published var labHistory: [LabHistory] = []
    @Published var labReport: LabReport?
    @Published var labImported = false
    @Published var labDiscovered: [String] = []
    @Published var labLive = LabProgress()
    @Published var notice: String?
    @Published var busy = false
    @Published var running = false {
        didSet {
            if running != oldValue {
                updatePowerActivity()
                if running {
                    runStarted = Date()
                    if UserDefaults.standard.bool(forKey: "focusDuringRuns") { focusRun = true }
                } else {
                    closeProgressView()
                    checkupEvent = nil
                }
            }
        }
    }
    @Published var live = LiveRun()
    @Published var draft = Draft() {
        didSet {
            if oldValue != draft { invalidate() }
        }
    }
    @Published var preview: PlanPreview?
    @Published var calibrate = false
    @Published var night = false
    @Published var window = NightWindow()
    @Published var report: Report?
    @Published var files: ReportFiles?

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        NSApp.activate(ignoringOtherApps: true)
        refresh()
        if UserDefaults.standard.bool(forKey: "floatOnLaunch") { showFloatingPanel() }
        if UserDefaults.standard.bool(forKey: "automaticUpdates") { checkVersion() }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        running && (page == .lab || page == .hardware)
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard running else { return .terminateNow }
        quitting = true
        cli.signal(stop: page == .lab || page == .hardware)
        return .terminateLater
    }

    private func invalidate() {
        preview = nil
        planFile = nil
        calibrate = false
        night = false
    }

    func perform(_ body: @escaping () async throws -> Void) {
        guard !busy else { return }
        busy = true
        notice = nil
        Task {
            defer {
                busy = false
                if quitting { NSApp.reply(toApplicationShouldTerminate: true) }
                else if let pendingVerification {
                    self.pendingVerification = nil
                    verifyCertificate(id: pendingVerification)
                }
            }
            do {
                // Finder can launch from a read-only disk image. Leave external CLIs' cwd intact.
                if selection.source == .bundled {
                    cli.workingDirectory = try folder()
                } else {
                    cli.workingDirectory = nil
                }
                try await body()
            } catch { notice = error.localizedDescription }
        }
    }

    func folder(_ name: String? = nil) throws -> URL {
        let manager = FileManager.default
        var url = try manager.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                  appropriateFor: nil, create: true)
            .appendingPathComponent("LocalBench", isDirectory: true)
        if let name { url.appendPathComponent(name, isDirectory: true) }
        try manager.createDirectory(at: url, withIntermediateDirectories: true,
                                    attributes: [.posixPermissions: 0o700])
        return url
    }

    private func applySelection(_ resolved: CLISelection) {
        if resolved.source != .selected {
            UserDefaults.standard.removeObject(forKey: "cliPath")
        }
        if selection != resolved {
            selection = resolved
            invalidate()
            page = .home
            discovered = []
            insights = nil
            dashboardRecords = []
            dashboardLatest = nil
            checkupSelection = nil
            quickHardware = false
            certificate = nil
            history = []
            labHistory = []
            labPlan = nil
            labCombined = false
            labModelInfo = nil
            labReport = nil
            labDiscovered = []
            labTab = .setup
            device = nil
            models = []
        }
    }

    func refresh() {
        guard !busy else { return }
        let saved = UserDefaults.standard.string(forKey: "cliPath")
        applySelection(CLISelection.resolve(selectedPath: saved))
        perform { [self] in
            do {
                device = try await cli.query(Device.self, at: executable, args: ["doctor"])
            } catch {
                // An override can still be executable after its runtime has been removed.
                let fallback = CLISelection.resolve()
                guard selection.source == .selected, fallback.source == .bundled else { throw error }
                applySelection(fallback)
                cli.workingDirectory = try folder()
                device = try await cli.query(Device.self, at: executable, args: ["doctor"])
                notice = tr("自选命令行无法启动或输出不兼容，已恢复内置命令行。", "The custom CLI failed to launch or produced incompatible output. Restored the bundled CLI.")
            }
            try await readHistory()
            await fetchInsights()
            try await readLabHistory()
            await refreshDashboard()
            if UserDefaults.standard.bool(forKey: "discoverServices") {
                try await readDiscovery()
            } else {
                models = try await cli.query([Model].self, at: executable, args: ["models", "list"])
            }
        }
    }

    private func readHistory() async throws {
        history = try await cli.query([HistoryItem].self, at: executable, args: ["history"])
    }

    func chooseExecutable() {
        let panel = NSOpenPanel()
        panel.message = tr("选择 localbench 命令行程序。按 ⌘⇧G 可输入完整路径。", "Choose the localbench executable. Press ⌘⇧G to enter a path.")
        guard panel.runModal() == .OK, let url = panel.url else { return }
        let resolved = CLISelection.resolve(selectedPath: url.path)
        guard resolved.path == url.path, resolved.source != .missing else {
            notice = tr("选择的文件不可执行。请指定有效的 localbench 程序。", "Select a valid executable localbench file.")
            return
        }
        UserDefaults.standard.set(url.path, forKey: "cliPath")
        refresh()
    }

    func restoreDefaultCLI() {
        UserDefaults.standard.removeObject(forKey: "cliPath")
        refresh()
    }

    func check() {
        guard draft.valid else { return }
        invalidate()
        perform { [self] in
            let file = try folder("Plans").appendingPathComponent(UUID().uuidString + ".json")
            let requested = draft
            let args = requested.planArguments(file: file)
            let response = try await cli.query(PlanPreview.self, at: executable, args: args)
            guard requested == draft else { return }
            preview = response
            planFile = file
        }
    }

    func start() {
        guard let file = planFile, let preview else { return }
        if night {
            guard preview.safeToSchedule, window.valid else { return }
            stream(window.arguments(file: file), end: window.end)
        } else {
            guard preview.safeToSchedule || (calibrate && preview.canCalibrate) else { return }
            stream(["run", file.path] + (calibrate ? ["--calibrate"] : []))
        }
    }

    func resume(_ id: String, calibrate: Bool) {
        stream(["resume", id] + (calibrate ? ["--calibrate"] : []))
    }

    func repeatRun(_ id: String, seed: UInt32?, calibrate: Bool) {
        var args = ["repeat", id]
        if let seed { args += ["--seed", String(seed)] }
        if calibrate { args.append("--calibrate") }
        stream(args)
    }

    func signal(stop: Bool) { cli.signal(stop: stop) }

    private func stream(_ args: [String], end: Date? = nil) {
        perform { [self] in
            cancelSleep()
            live = LiveRun(end: end)
            page = .progress
            running = true
            do {
                try await cli.invoke(executable, args: args) { [self] event in
                    live.receive(event)
                }
            } catch {
                notice = error.localizedDescription
            }
            running = false
            if quitting { return }
            handleCompletion(status: live.status)
            try await readHistory()
            if !live.run.isEmpty && history.contains(where: { $0.id == live.run }) {
                try await readReport(live.run)
            }
        }
    }

    func openReport(_ id: String) {
        perform { [self] in try await readReport(id) }
    }

    private func readReport(_ id: String) async throws {
        let dir = try folder("Reports")
        let paths = try await generateReport(id, to: dir)
        let result = try await Task.detached {
            let data = try Data(contentsOf: URL(fileURLWithPath: paths.json), options: .mappedIfSafe)
            return try decode(Report.self, from: data)
        }.value
        files = paths
        report = result
        page = .report(id)
    }

    private func generateReport(_ id: String, to dir: URL) async throws -> ReportFiles {
        try await cli.query(ReportFiles.self, at: executable, args: [
            "report", id, "--formats", "html,json", "--out", dir.path, "--language", language
        ])
    }

    func exportReport(_ id: String) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true
        panel.prompt = tr("导出脱敏报告", "Export redacted report")
        guard panel.runModal() == .OK, let destination = panel.url else { return }
        perform { [self] in
            let paths = try await generateReport(id, to: destination)
            NSWorkspace.shared.activateFileViewerSelecting([paths.html, paths.json].map {
                URL(fileURLWithPath: $0)
            })
        }
    }

    func showHTML() {
        guard let files else { return }
        NSWorkspace.shared.open(URL(fileURLWithPath: files.html))
    }
}
