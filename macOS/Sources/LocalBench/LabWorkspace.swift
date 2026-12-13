import AppKit
import BenchCore
import SwiftUI
import UniformTypeIdentifiers

enum LabTab: String, CaseIterable, Identifiable {
    case setup, results, history, community
    var title: String {
        switch self {
        case .setup: return tr("新建评测", "New run")
        case .results: return tr("对比结果", "Results")
        case .history: return tr("本地历史", "History")
        case .community: return tr("社区榜单", "Community")
        }
    }
    var id: String { rawValue }
}

struct LabProgress {
    var telemetry: [LabTelemetrySample] = []
    var resuming = false
    var run = ""
    var model = ""
    var suite = ""
    var status = ""
    var reason = ""
    var completed = 0
    var total = 0
    var started = Date()
    var stopping = false
    var phase = ""
    var round: Int?
    var caseId: String?
    var caseIndex: Int?
    var graded: Int?
    var caseTotal: Int?
    var elapsed: Double?
    var targetDuration: Double?
    var requests: Int?
    var visibleOutput = ""
    var predictedSeconds: Double?

    var fraction: Double? {
        if let elapsed, let targetDuration, targetDuration > 0 {
            return min(1, max(0, elapsed / targetDuration))
        }
        if let caseIndex, let caseTotal, caseTotal > 0 {
            return min(1, max(0, Double(graded ?? caseIndex) / Double(caseTotal)))
        }
        return nil
    }

    private mutating func resetDetail() {
        round = nil
        caseId = nil
        caseIndex = nil
        graded = nil
        caseTotal = nil
        elapsed = nil
        targetDuration = nil
        requests = nil
        visibleOutput = ""
        phase = ""
    }

    mutating func receive(_ event: Event) {
        let changedModel = event.model.map { $0 != model } ?? false
        let changedSuite = event.suite.map { $0 != suite } ?? false
        let changedRound = event.round.map { $0 != round } ?? false
        if changedModel || changedSuite || changedRound {
            resetDetail()
            if changedModel || changedSuite { telemetry = [] }
        }
        if let id = event.caseId, id != caseId { visibleOutput = ""; caseId = id }
        if let value = event.phase { phase = value }
        if let value = event.round { round = value }
        if let value = event.caseIndex ?? event.cases { caseIndex = value }
        if let value = event.cases { graded = value }
        if let value = event.caseTotal { caseTotal = value }
        if let value = event.elapsedS { elapsed = value }
        if let value = event.durationS { targetDuration = value }
        if let value = event.requests { requests = value }
        if let fragment = event.preview {
            visibleOutput = String((visibleOutput + fragment).suffix(4096))
        }
        if let sample = event.sample {
            telemetry.append(sample)
            if telemetry.count > 240 { telemetry.removeFirst(telemetry.count - 240) }
        }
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
            if labDiscovered.isEmpty { notice = tr("未发现模型。请检查本机服务或手动指定模型。", "No models found. Check the local service or specify a model manually.") }
        }
    }

    func refreshLabHistory() {
        perform { [self] in try await readLabHistory() }
    }

    func readLabHistory() async throws {
        labHistory = try await cli.query([LabHistory].self, at: executable, args: ["lab-history", "--all"])
    }

    func previewLabPlan() {
        guard labDraft.issue == nil else { return }
        let requested = labDraft
        labPlan = nil
        perform { [self] in
            let plan = try await cli.query(LabPlan.self, at: executable, args: requested.previewArguments + powerArguments + ["--language", language])
            if requested == labDraft { labPlan = plan }
        }
    }

    func readModelDetails(_ model: String) {
        let args = labDraft.modelDetails(for: model)
        perform { [self] in
            labModelInfo = try await cli.query(LabModelInfo.self, at: executable, args: args)
        }
    }

    func manageLab(_ action: LabHistoryAction, runs: [String]) {
        guard (1...500).contains(runs.count) else {
            notice = tr("一次可管理 1 至 500 条记录。", "Manage 1 to 500 runs at a time.")
            return
        }
        perform { [self] in
            _ = try await cli.query(LabHistoryChange.self, at: executable, args: action.arguments(runs))
            if action == .delete && (labCombined || (!labImported && runs.contains(labReport?.run ?? ""))) {
                labReport = nil
                labCombined = false
            }
            try await readLabHistory()
            await fetchInsights()
        }
    }

    func compareLab(_ ids: [String]) {
        guard (2...16).contains(ids.count) else { return }
        perform { [self] in
            let result = try await cli.query(LabReport.self, at: executable, args: ["lab-compare"] + ids)
            labReport = result
            labImported = false
            labCombined = true
            labTab = .results
        }
    }

    func retryRows(_ rows: Set<Int>) {
        guard !labImported, !labCombined, let args = labReport?.retryArguments(rows: rows) else { return }
        executeLab(args)
    }

    func startLab() {
        guard labDraft.issue == nil else { return }
        var arguments = labDraft.arguments + powerArguments
        if retainCases { arguments.append("--retain-cases") }
        if labDraft.canExportPatches, let output = sweOutput { arguments += ["--swe-predictions", output.path] }
        retainCases = false
        sweOutput = nil
        executeLab(arguments)
    }

    func resumeLab(_ run: String) {
        executeLab(["lab-resume", run])
    }

    private func executeLab(_ request: [String]) {
        perform { [self] in
            cancelSleep()
            let control = try folder("Controls").appendingPathComponent(UUID().uuidString, isDirectory: true)
            try FileManager.default.createDirectory(at: control, withIntermediateDirectories: false,
                                                    attributes: [.posixPermissions: 0o700])
            let file = control.appendingPathComponent("action")
            controlURL = file
            queueCommand = nil
            defer {
                controlURL = nil
                queueCommand = nil
                try? FileManager.default.removeItem(at: control)
            }
            labLive = LabProgress()
            if request.first == "lab" { labLive.predictedSeconds = labPlan?.estimatedSeconds }
            labLive.resuming = request.first == "lab-resume"
            running = true
            do {
                try await cli.invoke(executable, args: request + ["--control-file", file.path]) { [self] event in
                    labLive.receive(event)
                    if let phase = event.phase, ["paused", "resumed", "skipped"].contains(phase) {
                        queueCommand = nil
                    }
                }
            } catch {
                notice = labLive.stopping ? tr("已停止评测，请查看本地历史。", "Run stopped. Check your local history.") : error.localizedDescription
            }
            running = false
            if quitting { return }
            labLive.visibleOutput = ""
            handleCompletion(status: labLive.status)
            await fetchInsights()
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
        labCombined = false
        labImported = false
        labTab = .results
    }

    func loadLabReport() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json]
        panel.prompt = tr("打开评测报告", "Open report")
        guard panel.runModal() == .OK, let file = panel.url else { return }
        perform { [self] in
            // Treat imported files as data only. Never follow their output paths or run IDs.
            do {
                labReport = try await Task.detached { try LabReport.read(file) }.value
            } catch is DecodingError {
                throw CLIError(tr("无法读取此文件。请选择评测实验室导出的完整 JSON 报告。", "Could not read this file. Select a full JSON report exported from the Lab."))
            }
            labCombined = false
            labImported = true
            labTab = .results
        }
    }

    func exportLabReport(open: Bool = false) {
        guard !labImported, !labCombined, let report = labReport else { return }
        var destination: URL?
        if !open {
            let panel = NSOpenPanel()
            panel.canChooseFiles = false
            panel.canChooseDirectories = true
            panel.canCreateDirectories = true
            panel.prompt = tr("导出 HTML、JSON 和 CSV", "Export HTML, JSON & CSV")
            guard panel.runModal() == .OK, let dir = panel.url else { return }
            destination = dir
        }
        perform { [self] in
            let dir = try destination ?? folder("LabReports")
            let paths = try await cli.query(ReportFiles.self, at: executable, args: [
                "lab-show", report.run, "--out", dir.path, "--language", language
            ])
            let html = URL(fileURLWithPath: paths.html)
            if open {
                NSWorkspace.shared.open(html)
            } else {
                var files = [html, URL(fileURLWithPath: paths.json)]
                if let csv = paths.csv { files.append(URL(fileURLWithPath: csv)) }
                NSWorkspace.shared.activateFileViewerSelecting(files)
            }
        }
    }
}

func labTitle(_ id: String) -> String { LabSuite(rawValue: id)?.title ?? id }
func labBackend(_ id: String) -> String {
    if id == "mixed" { return tr("多种入口", "Multiple backends") }
    if id == "any" { return tr("不限入口", "Any backend") }
    return LabBackend(rawValue: id)?.title ?? id
}

func labDate(_ stamp: String) -> String {
    let iso = ISO8601DateFormatter()
    iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    let date = iso.date(from: stamp) ?? ISO8601DateFormatter().date(from: stamp)
    return date?.formatted() ?? stamp
}
