import AppKit
import BenchCore
import SwiftUI
import UniformTypeIdentifiers

enum LabTab: String, CaseIterable, Identifiable {
    case setup = "新建评测"
    case results = "对比结果"
    case history = "本地历史"
    case community = "社区榜单"
    var id: String { rawValue }
}

struct LabProgress {
    var run = ""
    var model = ""
    var suite = ""
    var status = ""
    var reason = ""
    var completed = 0
    var total = 0
    var started = Date()
    var stopping = false

    mutating func receive(_ event: Event) {
        if let id = event.run { run = id }
        if let active = event.model { model = active }
        if let active = event.suite { suite = active }
        if let n = event.completed { completed = n }
        if let n = event.total { total = n }
        if event.status == "running" { reason = "" }
        if let message = event.reason { reason = message }
        if let result = event.status { status = result }
    }
}

extension Workspace {
    func discoverLabModels() {
        let request = labDraft.discovery
        labDiscovered = []
        perform { [self] in
            labDiscovered = try await cli.query([String].self, at: executable, args: request)
            if labDiscovered.isEmpty { notice = "未发现模型。请检查本机服务或手动指定模型。" }
        }
    }

    func refreshLabHistory() {
        perform { [self] in try await readLabHistory() }
    }

    private func readLabHistory() async throws {
        labHistory = try await cli.query([LabHistory].self, at: executable, args: ["lab-history"])
    }

    func startLab() {
        guard labDraft.issue == nil else { return }
        let request = labDraft.arguments
        perform { [self] in
            labLive = LabProgress()
            running = true
            do {
                try await cli.invoke(executable, args: request) { [self] event in
                    labLive.receive(event)
                }
            } catch {
                notice = labLive.stopping ? "已停止评测，请查看本地历史。" : error.localizedDescription
            }
            running = false
            if quitting { return }
            try await readLabHistory()
            if !labLive.run.isEmpty, labHistory.contains(where: { $0.run == labLive.run }) {
                try await readLabReport(labLive.run)
            } else if !labLive.reason.isEmpty {
                notice = labLive.reason
            }
        }
    }

    func stopLab() {
        guard page == .lab && running else { return }
        labLive.stopping = true
        signal(stop: true)
    }

    func showLabReport(_ id: String) {
        perform { [self] in try await readLabReport(id) }
    }

    private func readLabReport(_ id: String) async throws {
        labReport = try await cli.query(LabReport.self, at: executable, args: ["lab-show", id])
        labImported = false
        labTab = .results
    }

    func loadLabReport() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json]
        panel.prompt = "打开评测报告"
        guard panel.runModal() == .OK, let file = panel.url else { return }
        perform { [self] in
            // Treat imported files as data only. Never follow their output paths or run IDs.
            do {
                labReport = try await Task.detached { try LabReport.read(file) }.value
            } catch is DecodingError {
                throw CLIError("无法读取此文件。请选择评测实验室导出的完整 JSON 报告。")
            }
            labImported = true
            labTab = .results
        }
    }

    func exportLabReport(open: Bool = false) {
        guard !labImported, let report = labReport else { return }
        var destination: URL?
        if !open {
            let panel = NSOpenPanel()
            panel.canChooseFiles = false
            panel.canChooseDirectories = true
            panel.canCreateDirectories = true
            panel.prompt = "导出 HTML 与 JSON"
            guard panel.runModal() == .OK, let dir = panel.url else { return }
            destination = dir
        }
        perform { [self] in
            let dir = try destination ?? folder("LabReports")
            let paths = try await cli.query(ReportFiles.self, at: executable, args: [
                "lab-show", report.run, "--out", dir.path
            ])
            let html = URL(fileURLWithPath: paths.html)
            if open {
                NSWorkspace.shared.open(html)
            } else {
                NSWorkspace.shared.activateFileViewerSelecting([html, URL(fileURLWithPath: paths.json)])
            }
        }
    }
}

func labTitle(_ id: String) -> String { LabSuite(rawValue: id)?.title ?? id }
func labBackend(_ id: String) -> String { LabBackend(rawValue: id)?.title ?? id }

func labDate(_ stamp: String) -> String {
    let iso = ISO8601DateFormatter()
    iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    let date = iso.date(from: stamp) ?? ISO8601DateFormatter().date(from: stamp)
    return date?.formatted() ?? stamp
}
