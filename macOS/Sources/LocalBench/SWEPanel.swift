import AppKit
import BenchCore
import SwiftUI
import UniformTypeIdentifiers

@MainActor
struct SWEPanel: View {
    @EnvironmentObject private var app: Workspace
    @State private var predictions: URL?
    @State private var report: URL?
    @State private var consent = false

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Divider()
            Text("SWE-bench Verified").font(.headline)
            Text(tr("仅可为一个真实模型、一个配置、一次重复和单独的自定义套件另存预测。",
                    "Prediction export requires one real model, one configuration, one repeat and only the custom suite."))
                .font(.caption).foregroundStyle(.secondary)
            if let output = app.sweOutput {
                HStack {
                    Text(output.path).font(.caption.monospaced()).textSelection(.enabled)
                    Spacer()
                    Button(tr("取消导出", "Cancel export")) { app.sweOutput = nil }
                }
            } else {
                Button(tr("另存本次预测补丁…", "Save predictions from this run…")) { consent = true }
                    .disabled(!app.labDraft.canExportPatches)
            }
            DisclosureGroup(tr("核对外部评测结果", "Check external evaluation results")) {
                verification
            }
        }
        .alert(tr("允许保存代码补丁？", "Save generated patches?"), isPresented: $consent) {
            Button(tr("取消", "Cancel"), role: .cancel) {}
            Button(tr("选择新文件", "Choose a new file")) { destination() }
        } message: {
            Text(tr("补丁将包含模型原文，可能涉及私有源码和未经验证的代码。请妥善保管，切勿直接运行。",
                    "Patches contain raw model output and may contain private or untrusted code. Store them securely and do not run them directly."))
        }
    }

    private var verification: some View {
        VStack(alignment: .leading, spacing: 9) {
            Text(tr("选择已用官方工具评估的预测文件及对应结果。此处只核对提交范围和汇总数量，不执行补丁。",
                    "Choose predictions already evaluated by the official harness and its result file. Only submission IDs and counts are checked. Patches are never executed here."))
                .font(.caption).foregroundStyle(.secondary)
            HStack {
                Button(tr("选择预测 JSONL", "Choose predictions JSONL")) {
                    if let url = choose("jsonl") { predictions = url; app.sweSummary = nil }
                }
                Text(predictions?.lastPathComponent ?? "—").lineLimit(1)
                Spacer()
                Button(tr("选择结果 JSON", "Choose results JSON")) {
                    if let url = choose("json") { report = url; app.sweSummary = nil }
                }
                Text(report?.lastPathComponent ?? "—").lineLimit(1)
            }
            Button(tr("核对", "Check selection")) { verify() }.disabled(predictions == nil || report == nil)
            if let summary = app.sweSummary {
                statistics(summary)
            }
        }.padding(.top, 8)
    }

    private func statistics(_ data: SWEStats) -> some View {
        VStack(alignment: .leading, spacing: 7) {
            HStack {
                Metric(tr("已提交", "Submitted"), String(data.submitted))
                Metric(tr("解决数", "Resolved"), String(data.resolved))
                Metric(tr("解决率", "Resolution rate"), labValue(data.resolveRate * 100, "%"))
                Metric(tr("空补丁", "Empty patches"), String(data.emptyPatch))
                Metric(tr("错误", "Errors"), String(data.errors))
            }
            Text(data.run).font(.caption.monospaced()).textSelection(.enabled)
            Text("SHA-256  " + data.predictionsSha256).font(.caption.monospaced()).textSelection(.enabled)
            Text(tr("请与原报告中的预测摘要核对。匹配的问题编号无法证明补丁内容一致。",
                    "Compare the digest with the original report. Matching task IDs cannot verify patch contents."))
                .foregroundStyle(.secondary).font(.caption)
        }
    }

    private func destination() {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "predictions.jsonl"
        if let type = UTType(filenameExtension: "jsonl") { panel.allowedContentTypes = [type] }
        guard panel.runModal() == .OK, let url = panel.url else { return }
        guard !FileManager.default.fileExists(atPath: url.path) else {
            app.notice = tr("目标文件已存在，请选择新文件。", "The destination exists. Choose a new file.")
            return
        }
        app.sweOutput = url
    }

    private func choose(_ ext: String) -> URL? {
        let panel = NSOpenPanel()
        if let type = UTType(filenameExtension: ext) { panel.allowedContentTypes = [type] }
        return panel.runModal() == .OK ? panel.url : nil
    }

    private func verify() {
        guard let report, let predictions else { return }
        app.sweSummary = nil
        let arguments = ["swe-summary", report.path, "--predictions", predictions.path]
        app.perform {
            app.sweSummary = try await app.cli.query(SWEStats.self, at: app.executable, args: arguments)
        }
    }
}

