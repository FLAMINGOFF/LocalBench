import AppKit
import BenchCore
import SwiftUI
import UniformTypeIdentifiers

private struct TaskFile: Decodable {
    let count: Int
    let sha256: String
    let dataset: String?
    let path: String?
    let name: String?
}

private struct ProtocolCatalog: Decodable {
    struct Profile: Decodable {
        let standard: String
        let repository: String
    }
    let standards: [Profile]
}

private struct InterruptedRuns: Decodable {
    struct Record: Decodable {
        let run: String
        let status: String
        let action: String
        let unresolved: Int
    }
    let sessions: [Record]
    let unreadable: [String]
}

@MainActor
struct TaskLibrary: View {
    @EnvironmentObject private var app: Workspace
    @State private var selected = "daily"
    @State private var category = "all"
    @State private var generated: TaskFile?
    @State private var installed: [TaskFile] = []
    @State private var catalog: [ProtocolCatalog.Profile] = []
    @State private var inspection: TaskFile?
    @State private var manifest: URL?
    @State private var recovery: InterruptedRuns?
    @State private var pending: InterruptedRuns.Record?

    private var categories: [(String, String)] {
        [("all", tr("所有类别", "All categories")), ("writing", tr("写作", "Writing")),
         ("translation", tr("翻译", "Translation")), ("office", tr("办公", "Office")),
         ("programming", tr("编程", "Programming")), ("documents", tr("文档", "Documents")),
         ("knowledge", tr("知识库", "Knowledge")), ("agent", tr("智能体", "Agent")),
         ("memory", tr("多轮记忆", "Memory")), ("data", tr("数据分析", "Data analysis")),
         ("multimodal", tr("多模态", "Multimodal"))]
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Panel(tr("生成测试题库", "Create a task pack"), icon: "square.grid.2x2") {
                Picker(tr("来源", "Source"), selection: $selected) {
                    Text(tr("日常工作", "Daily work")).tag("daily")
                    Text(tr("原创题目", "Authored")).tag("authored")
                    Text(tr("隐藏答案", "Concealed")).tag("concealed")
                }.pickerStyle(.segmented).labelsHidden()
                if selected != "concealed" {
                    Picker(tr("类别", "Category"), selection: $category) {
                        ForEach(categories, id: \.0) { item in Text(item.1).tag(item.0) }
                    }.frame(maxWidth: 360)
                } else {
                    Text(tr("请把独立答案文件留在本机。测试时只加载题目，完成后使用 task-score 评分。",
                            "Keep the answer key private. Load only the prompts and grade separately with task-score."))
                }
                Button(tr("选择保存位置并生成…", "Choose folder and create…"), action: create)
                    .buttonStyle(.borderedProminent)
                if let generated { row(generated) }
            }
            plugins
            Panel(tr("公开基准", "Public benchmarks"), icon: "list.clipboard") {
                Text(tr("本地导出与外部评测结果核对。需要自行准备有权使用的数据集与评测器。",
                        "Export local predictions and check external results. Supply licensed datasets and evaluators."))
                HStack {
                    Button(tr("显示支持的基准", "Show benchmark profiles")) {
                        app.perform {
                            catalog = try await app.cli.query(ProtocolCatalog.self, at: app.executable, args: ["standards"]).standards
                        }
                    }
                    Link(tr("评测指南", "Evaluation guide"), destination: URL(string: "https://github.com/FLAMINGOFF/LocalBench/blob/main/docs/tasks.md")!)
                }
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 150))], alignment: .leading) {
                    ForEach(catalog, id: \.standard) { entry in
                        if let url = URL(string: entry.repository), url.scheme == "https" {
                            Link(entry.standard, destination: url)
                        } else { Text(entry.standard) }
                    }
                }
            }
            recover
        }.disabled(app.busy)
    }

    private var plugins: some View {
        Panel(tr("本地题库插件", "Local task plug-ins"), icon: "puzzlepiece.extension") {
            Text(tr("只接收纯数据 JSON。请先检查来源和摘要，安装后仍需手动选择模型。",
                    "Data-only JSON. Check the source and digest before installing. Choose a model separately."))
            HStack {
                Button(tr("检查插件…", "Inspect plug-in…"), action: inspect)
                Button(tr("查看已安装插件", "Show installed")) {
                    app.perform {
                        installed = try await app.cli.query([TaskFile].self, at: app.executable, args: ["plugin", "list"])
                    }
                }
            }
            if let inspection, let manifest {
                Text((inspection.name ?? "") + " · SHA-256 " + inspection.sha256)
                    .font(.caption.monospaced()).textSelection(.enabled)
                Button(tr("确认安装", "Install this version")) {
                    app.perform {
                        generated = try await app.cli.query(TaskFile.self, at: app.executable,
                            args: ["plugin", "install", manifest.path, "--sha256", inspection.sha256])
                        self.inspection = nil
                        installed = try await app.cli.query([TaskFile].self, at: app.executable, args: ["plugin", "list"])
                    }
                }
            }
            ForEach(installed, id: \.sha256) { row($0) }
        }
    }

    private var recover: some View {
        Panel(tr("中断恢复", "Resume interrupted runs"), icon: "clock.arrow.circlepath") {
            Button(tr("检查本机恢复记录", "Inspect recovery records")) {
                app.perform {
                    recovery = try await app.cli.query(InterruptedRuns.self, at: app.executable, args: ["recovery"])
                }
            }
            if let recovery {
                if !recovery.unreadable.isEmpty { Text(recovery.unreadable.joined(separator: ", ")).foregroundStyle(.orange) }
                else if recovery.sessions.isEmpty { Text(tr("没有未完成的记录。", "No interrupted sessions.")) }
                ForEach(recovery.sessions.prefix(20), id: \.run) { entry in
                    HStack {
                        Text(String(entry.run.prefix(12)) + " · " + entry.status).monospaced()
                        Spacer()
                        Button(tr("恢复…", "Resume…")) { pending = entry }
                    }
                }
            }
        }.confirmationDialog(tr("复核配置并继续运行？", "Recheck configuration and resume?"),
                              isPresented: Binding(get: { pending != nil }, set: { if !$0 { pending = nil } }),
                              presenting: pending) { entry in
            Button(tr("继续", "Continue")) {
                if entry.action == "lab-resume" { app.resumeLab(entry.run) }
                else { app.resume(entry.run, calibrate: false) }
            }
        } message: { entry in
            Text(tr("此操作可能重新加载本地模型。待核实的资源数量 ", "This may reload local models. Unresolved resources ") + String(entry.unresolved))
        }
    }

    private func row(_ item: TaskFile) -> some View {
        HStack {
            Text((item.name ?? tr("已生成", "Created")) + " · " + String(item.count))
            Spacer()
            if let path = item.dataset ?? item.path {
                Button(tr("在访达中显示", "Show in Finder")) {
                    NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
                }
                Button(tr("载入实验室", "Load in Lab")) {
                    app.labDraft = app.labDraft.workloadReplay(path)
                    app.retainCases = false
                    app.sweOutput = nil
                    app.sleepAfterRun = false
                    app.labTab = .setup
                    app.page = .lab
                }
            }
        }
    }

    private func inspect() {
        let picker = NSOpenPanel()
        picker.allowedContentTypes = [.json]
        guard picker.runModal() == .OK, let url = picker.url else { return }
        manifest = url
        inspection = nil
        app.perform {
            inspection = try await app.cli.query(TaskFile.self, at: app.executable, args: ["plugin", "inspect", url.path])
        }
    }

    private func create() {
        let picker = NSOpenPanel()
        picker.canChooseDirectories = true
        picker.canChooseFiles = false
        guard picker.runModal() == .OK, let url = picker.url else { return }
        let path = url.appendingPathComponent("LocalBench-" + selected + "-" + String(UUID().uuidString.prefix(8)))
        var args = ["task-pack", selected, "--out", path.path]
        if selected != "concealed", category != "all" { args += ["--category", category] }
        app.perform {
            generated = try await app.cli.query(TaskFile.self, at: app.executable, args: args)
        }
    }
}
