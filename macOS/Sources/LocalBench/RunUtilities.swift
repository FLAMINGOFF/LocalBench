import AppKit
import BenchCore
import SwiftUI
import UniformTypeIdentifiers

private struct DiagnosticFile: Decodable {
    let path: String
}

extension Workspace {
    func cancelSleep() {
        sleepTask?.cancel()
        sleepTask = nil
        sleepDeadline = nil
    }

    func handleCompletion(status: String) {
        notifyCompletion(status: status)
        let requested = sleepAfterRun
        sleepAfterRun = false
        guard requested, ["complete", "completed"].contains(status) else { return }
        cancelSleep()
        sleepDeadline = Date().addingTimeInterval(60)
        sleepTask = Task { [weak self] in
            do { try await Task.sleep(nanoseconds: 60_000_000_000) }
            catch { return }
            guard let self, !Task.isCancelled, self.sleepDeadline != nil else { return }
            self.sleepDeadline = nil
            self.sleepTask = nil
            guard !self.busy, !self.running else {
                self.notice = tr("应用正在处理其他任务，已取消睡眠。", "Sleep cancelled because another task is active.")
                return
            }
            let process = Process()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/pmset")
            process.arguments = ["sleepnow"]
            do {
                try process.run()
                await Task.detached { process.waitUntilExit() }.value
                if process.terminationStatus != 0 {
                    self.notice = tr("系统未允许睡眠。", "The system declined the sleep request.")
                }
            } catch { self.notice = error.localizedDescription }
        }
    }

    func exportDiagnostics() {
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.json]
        panel.nameFieldStringValue = "LocalBench-diagnostics.json"
        guard panel.runModal() == .OK, let file = panel.url else { return }
        perform { [self] in
            let result = try await cli.query(DiagnosticFile.self, at: executable,
                                             args: ["diagnostics", "--out", file.path])
            let url = URL(fileURLWithPath: result.path)
            diagnosticsPath = url
            NSWorkspace.shared.activateFileViewerSelecting([url])
        }
    }

    func revealCrashReports() {
        let reports = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Logs/DiagnosticReports", isDirectory: true)
        let files = (try? FileManager.default.contentsOfDirectory(at: reports, includingPropertiesForKeys: nil)) ?? []
        let matches = files.filter {
            let name = $0.lastPathComponent.lowercased()
            return name.hasPrefix("localbench") && ["ips", "crash"].contains($0.pathExtension)
        }
        if matches.isEmpty {
            diagnosticsMessage = tr("没有找到 LocalBench 崩溃报告。", "No LocalBench crash reports found.")
        } else {
            diagnosticsMessage = nil
            NSWorkspace.shared.activateFileViewerSelecting(matches)
        }
    }
}

@MainActor
struct DiagnosticsPanel: View {
    @EnvironmentObject private var app: Workspace

    var body: some View {
        Panel(tr("故障诊断", "Troubleshooting"), icon: "doc.text.magnifyingglass") {
            Text(tr("导出本地诊断摘要或在访达中查看系统崩溃报告。崩溃报告可能含敏感信息，分享前请检查。不会自动上传。",
                    "Save a local diagnostic summary or reveal system crash reports in Finder. Review crash reports for private data before sharing. Nothing is uploaded automatically."))
                .font(.callout).foregroundStyle(.secondary)
            HStack {
                Button(tr("导出诊断摘要", "Export diagnostics")) { app.exportDiagnostics() }
                Button(tr("查找崩溃报告", "Find crash reports")) { app.revealCrashReports() }
            }
            if let url = app.diagnosticsPath {
                Text(url.path).textSelection(.enabled).font(.caption.monospaced())
            }
            if let note = app.diagnosticsMessage { Text(note).foregroundStyle(.secondary) }
        }
    }
}

@MainActor
struct SleepToggle: View {
    @EnvironmentObject private var app: Workspace

    var body: some View {
        Toggle(tr("本次评测成功后 60 秒让 Mac 睡眠", "Sleep this Mac 60 seconds after this run succeeds"),
               isOn: $app.sleepAfterRun)
    }
}

@MainActor
struct SleepCountdown: View {
    @EnvironmentObject private var app: Workspace
    let deadline: Date

    var body: some View {
        HStack {
            Image(systemName: "moon.fill")
            TimelineView(.periodic(from: .now, by: 1)) { frame in
                let remaining = max(0, Int(ceil(deadline.timeIntervalSince(frame.date))))
                Text(tr("Mac 将在 \(remaining) 秒后睡眠", "Mac will sleep in \(remaining) seconds"))
                    .monospacedDigit()
            }
            Spacer()
            Button(tr("取消睡眠", "Cancel sleep")) { app.cancelSleep() }
        }.padding(12).background(Color.indigo.opacity(0.1))
    }
}

@MainActor
struct BenchCommands: Commands {
    @ObservedObject var app: Workspace
    @Environment(\.openWindow) private var openWindow

    var body: some Commands {
        CommandMenu(tr("评测", "Benchmarks")) {
            Button(paletteTitle) {
                openWindow(id: "main")
                NSApp.activate(ignoringOtherApps: true)
                app.showPalette = true
            }.keyboardShortcut("k").disabled(app.busy || app.showPalette)
            Group {
                Button(tr("工具箱", "Toolbox")) { show(.toolbox) }.keyboardShortcut("6").disabled(app.busy)
                Button(tr("创建或编辑题集", "Create or edit dataset")) {
                    app.labTab = .setup
                    show(.lab)
                    app.taskEditor = true
                }.keyboardShortcut("e", modifiers: [.command, .shift]).disabled(app.busy)
            }
            Button(tr("首页", "Home")) { show(.home) }.keyboardShortcut("1").disabled(app.busy)
            Button(tr("新建评测", "Lab setup")) {
                app.labTab = .setup
                show(.lab)
            }.keyboardShortcut("2").disabled(app.busy)
            Button(tr("本地历史", "Lab history")) {
                app.labTab = .history
                show(.lab)
                app.refreshLabHistory()
            }.keyboardShortcut("3").disabled(app.busy)
            Button(tr("AI 体检", "AI checkup")) { show(.hardware) }.keyboardShortcut("4").disabled(app.busy)
            Button(tr("测试计划", "Test plan")) { show(.plan) }.keyboardShortcut("5").disabled(app.busy)
            Divider()
            Button(tr("打开实验室报告", "Open Lab report")) {
                show(.lab)
                app.loadLabReport()
            }.keyboardShortcut("o").disabled(app.busy)
            Button(tr("停止评测", "Stop test")) {
                if app.page == .lab { app.stopLab() } else { app.signal(stop: true) }
            }.keyboardShortcut(".").disabled(!app.running)
            Button(tr("设置与诊断", "Settings & diagnostics")) {
                show(.preferences)
            }.keyboardShortcut(",").disabled(app.busy)
        }
    }

    private func show(_ page: Page) {
        openWindow(id: "main")
        NSApp.activate(ignoringOtherApps: true)
        app.page = page
    }
}
