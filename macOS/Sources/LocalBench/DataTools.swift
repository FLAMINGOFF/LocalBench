import AppKit
import BenchCore
import SwiftUI

private struct LocalSnapshot: Decodable {
    let path: String
    let count, bytes: Int
}

private struct WorkloadPreview: Decodable {
    struct Item: Decodable {
        let prompt, rubric: String
    }
    let count, labelled, duplicates: Int
    let redactions: [String: Int]
    let preview: [Item]
    let path: String?
}

@MainActor
struct DataTools: View {
    @EnvironmentObject private var app: Workspace
    @AppStorage("historyDirectory") private var dataHome = ""
    @State private var snapshot: LocalSnapshot?
    @State private var restored: String?
    @State private var workload: WorkloadPreview?
    @State private var source: URL?
    @State private var switched = false
    @State private var audit: String?
    private var forcedPath: String? { ProcessInfo.processInfo.environment["LOCALBENCH_HOME"] }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            workloadPanel
            transferPanel
            auditPanel
            RollbackPanel()
        }.disabled(app.busy)
    }

    private var workloadPanel: some View {
        Panel(tr("个人工作负载回放", "Personal workload replay"), icon: "text.bubble") {
            Text(tr("导入本地 JSONL，每行包含 prompt 或 messages。无参考答案的请求只测性能。会尝试遮盖常见敏感信息，请复查全部内容后再运行。", "Import local JSONL with prompt or messages. Unlabelled requests measure performance only. Review the entire file after automatic redaction."))
                .foregroundStyle(.secondary)
            HStack {
                Button(tr("选择并预览…", "Choose and preview…")) {
                    guard let url = chooseFile() else { return }
                    source = nil
                    workload = nil
                    app.perform {
                        workload = try await app.cli.query(WorkloadPreview.self, at: app.executable, args: ["workload", url.path])
                        source = url
                    }
                }
                if let source {
                    Text(source.lastPathComponent).lineLimit(1).truncationMode(.middle)
                    Spacer()
                    Button(tr("保存处理后的题库…", "Save processed dataset…")) {
                        guard let out = destination("workload.jsonl") else { return }
                        app.perform {
                            workload = try await app.cli.query(WorkloadPreview.self, at: app.executable,
                                                             args: ["workload", source.path, "--out", out.path])
                            NSWorkspace.shared.activateFileViewerSelecting([out])
                        }
                    }
                }
            }
            if let workload {
                let removed = workload.redactions.values.reduce(0, +)
                Text(tr("请求 \(workload.count) · 含答案 \(workload.labelled) · 去重 \(workload.duplicates) · 遮盖 \(removed)",
                        "Requests \(workload.count) · Labelled \(workload.labelled) · Duplicates \(workload.duplicates) · Masked \(removed)"))
                    .font(.callout.monospacedDigit())
                DisclosureGroup(tr("预览前三条提示词", "Preview first three prompts")) {
                    ForEach(workload.preview.indices, id: \.self) { i in
                        Text(verbatim: workload.preview[i].prompt).lineLimit(6).textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                if let path = workload.path {
                    Text(quickText("沿用当前模型与入口，重置其他评测选项。多轮对话需要兼容的本机服务。",
                                   "Keeps the models and backend. Other settings reset. Chat history requires a compatible local service.",
                                   "モデルと接続先のみ保持します。会話履歴には対応するローカルサービスが必要です。",
                                   "모델과 백엔드만 유지합니다. 대화 기록에는 호환되는 로컬 서비스가 필요합니다."))
                        .font(.caption).foregroundStyle(.secondary)
                    Button(tr("载入实验室设置", "Load into Lab setup")) {
                        app.labDraft = app.labDraft.workloadReplay(path)
                        app.retainCases = false
                        app.sweOutput = nil
                        app.sleepAfterRun = false
                        app.labTab = .setup
                        app.page = .lab
                    }.buttonStyle(.borderedProminent)
                }
            }
        }
    }

    private var transferPanel: some View {
        Panel(tr("备份与恢复", "Backup and restore"), icon: "externaldrive") {
            Text(tr("备份包括历史、私有回答和复核备注。文件未加密，请妥善保管。仅恢复自己创建的可信备份，恢复会新建目录，原数据保留。", "Backups include histories, retained text and notes in an unencrypted file. Keep it private. Restore only your own trusted backups into a new folder. Original data stays in place."))
                .foregroundStyle(.secondary)
            HStack {
                Button(tr("创建备份…", "Create backup…"), action: backup)
                Button(tr("恢复到新目录…", "Restore to new folder…"), action: restore)
                Spacer()
                if forcedPath == nil && !dataHome.isEmpty {
                    Button(tr("恢复默认位置", "Use default location")) { dataHome = ""; switched = true }
                }
            }
            if let snapshot {
                Text("\(snapshot.count) · " + ByteCountFormatter.string(fromByteCount: Int64(snapshot.bytes), countStyle: .file))
                Text(verbatim: snapshot.path).textSelection(.enabled).font(.caption.monospaced())
            }
            if let restored, forcedPath == nil, dataHome != restored {
                Button(tr("下次启动使用已恢复的数据", "Use restored history on next launch")) {
                    dataHome = restored
                    switched = true
                }.buttonStyle(.borderedProminent)
            }
            Text(tr("下次启动的数据目录", "Data directory on next launch") + " · " + (forcedPath ?? (dataHome.isEmpty ? "~/.localbench" : dataHome)))
                .font(.caption).textSelection(.enabled)
            if switched { Text(tr("请退出并重新打开应用。", "Quit and reopen the app.")).foregroundStyle(.teal) }
        }
    }

    private var auditPanel: some View {
        Panel(tr("题库检查", "Dataset audit"), icon: "checklist") {
            Text(tr("检查当前实验室设置中的题库，或根据本机实测历史校准题目难度。", "Inspect the current Lab banks or calibrate difficulty from local measurements."))
                .foregroundStyle(.secondary)
            HStack {
                Button(tr("检查题库", "Audit banks")) {
                    let draft = app.labDraft
                    app.perform {
                        var output = [String]()
                        let exclude: Set<String> = ["performance", "stress", "mixed", "resident", "startup", "prefix", "soak", "embedding", "reranker", "prefill", "decode"]
                        for id in draft.suites.map(\.rawValue).sorted() where !exclude.contains(id) {
                            var args = ["lab-audit", "--suite", id, "--seed", String(draft.seed), "--context", String(draft.context)]
                            if id == "custom" { args += ["--dataset", draft.dataset, "--format", draft.experiments.format] }
                            let data = try await app.cli.invoke(app.executable, args: args)
                            output.append(id + "\n" + formatted(data))
                        }
                        audit = output.isEmpty ? tr("请先选择题库。", "Select a task bank first.") : output.joined(separator: "\n\n")
                    }
                }
                Button(tr("校准并导出…", "Calibrate and export…")) {
                    guard let url = destination("LocalBench-calibration.json") else { return }
                    app.perform {
                        try await app.readLabHistory()
                        let ids = app.labHistory.filter { !$0.synthetic && $0.status == "complete" }.prefix(64).map(\.run)
                        guard !ids.isEmpty else { throw CLIError(tr("没有本机实测记录。", "No local measurements.")) }
                        try await app.cli.invoke(app.executable, args: ["lab-calibrate"] + ids + ["--out", url.path])
                        NSWorkspace.shared.activateFileViewerSelecting([url])
                    }
                }
            }
            if let audit {
                ScrollView { Text(verbatim: audit).font(.caption.monospaced()).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading) }
                    .frame(maxHeight: 240)
            }
        }
    }

    private func formatted(_ data: Data) -> String {
        guard let obj = try? JSONSerialization.jsonObject(with: data),
              let out = try? JSONSerialization.data(withJSONObject: obj, options: [.prettyPrinted, .sortedKeys]) else { return "" }
        return String(decoding: out, as: UTF8.self)
    }

    private func chooseFile() -> URL? {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        return panel.runModal() == .OK ? panel.url : nil
    }

    private func destination(_ name: String) -> URL? {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = name
        panel.message = tr("请选择新文件，已有文件不会被覆盖。", "Choose a new file. Existing files are preserved.")
        return panel.runModal() == .OK ? panel.url : nil
    }

    private func backup() {
        guard let url = destination("LocalBench-\(UUID().uuidString.prefix(8)).zip") else { return }
        app.perform {
            snapshot = try await app.cli.query(LocalSnapshot.self, at: app.executable, args: ["backup", "--out", url.path])
        }
    }

    private func restore() {
        guard let url = chooseFile() else { return }
        let folder = NSOpenPanel()
        folder.canChooseDirectories = true
        folder.canChooseFiles = false
        folder.prompt = tr("选择父目录", "Choose parent folder")
        guard folder.runModal() == .OK, let parent = folder.url else { return }
        let dest = parent.appendingPathComponent("LocalBench-\(UUID().uuidString.prefix(8))")
        app.perform {
            snapshot = try await app.cli.query(LocalSnapshot.self, at: app.executable, args: ["restore", url.path, "--into", dest.path])
            restored = dest.path
        }
    }
}
