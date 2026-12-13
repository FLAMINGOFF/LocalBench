import AppKit
import BenchCore
import SwiftUI

@MainActor
struct TuningActions: View {
    @EnvironmentObject private var app: Workspace
    let options: [TuningOption]
    let synthetic: Bool
    @State private var runtime = "llama.cpp"
    @State private var template: ParameterTemplate?
    @State private var verification: RetestResult?
    @State private var verifying = false
    @State private var selected = 0

    var body: some View {
        Panel(tr("候选配置", "Candidate configuration"), icon: "scope") {
            if options.isEmpty {
                Text(tr("需要至少两档可比配置，每档重复两次。能效需要完整功耗，质量需要同题对照。", "Compare at least two settings with two repetitions each. Efficiency needs continuous power, accuracy needs matched questions."))
                    .foregroundStyle(.secondary)
            } else {
                if synthetic { Text(tr("仅演示，无法验证", "Demo only. Cannot verify.")).foregroundStyle(.orange) }
                Picker(tr("实测组", "Measured group"), selection: $selected) {
                    ForEach(Array(options.enumerated()), id: \.element.id) { i, row in
                        Text(label(row)).tag(i)
                    }
                }.disabled(app.busy)
                if options.indices.contains(selected) {
                    actions(options[selected])
                }
                if verifying {
                    HStack {
                        ProgressView().controlSize(.small)
                        Button(tr("停止复测", "Stop retest")) { app.signal(stop: true) }
                    }
                }
                if let result = verification {
                    Text([result.reason, advisorAmount(result.before) + " → " + advisorAmount(result.after), result.run].joined(separator: " · "))
                        .foregroundStyle(result.verified ? Color.green : Color.orange).textSelection(.enabled)
                }
                if let value = template {
                    Text(value.runtime + " · " + value.form).bold()
                    if !value.sameRuntime {
                        Text(tr("跨框架模板，需要单独验证。", "Different runtime. Test this template separately.")).foregroundStyle(.orange)
                    }
                    Text(tr("请替换 MODEL 和 PROMPT，并手动核对", "Replace MODEL and PROMPT. Check manually") + " · " + value.manual.joined(separator: ", "))
                    Text(value.text).font(.system(.caption, design: .monospaced)).textSelection(.enabled)
                    Button(tr("另存 JSON…", "Save JSON…")) { save(value) }
                }
            }
        }.onChange(of: selected) { _ in reset() }
            .onChange(of: options.map(\.id)) { _ in selected = 0; reset() }
            .onChange(of: runtime) { _ in template = nil }
    }

    private func reset() {
        template = nil
        verification = nil
    }

    private func label(_ row: TuningOption) -> String {
        [row.model, row.backend, labTitle(row.suite), String(row.context) + " ctx", "×" + String(row.width),
         row.kv ?? row.quantization, String(row.run.prefix(8)), "#" + String(row.row)].joined(separator: " · ")
    }

    @ViewBuilder private func actions(_ row: TuningOption) -> some View {
        HStack {
            Metric(TuningOption.title(row.goal), advisorAmount(row.score))
            Metric(tr("配置数", "Candidates"), String(row.candidates))
            Metric(tr("重复", "Repeats"), String(row.support))
            Metric("token/s", advisorAmount(row.throughputTps))
            Metric("P95", seconds(row.p95S))
        }
        HStack {
            Button(tr("独立复测", "Retest independently")) { retest(row) }.buttonStyle(.borderedProminent)
            Spacer()
            Picker("", selection: $runtime) {
                ForEach(TuningOption.runtimes, id: \.self) { Text($0).tag($0) }
            }.frame(width: 160)
            Button(tr("导出参数", "Export parameters")) {
                let request = row.parameters(runtime)
                app.perform { template = try await app.cli.query(ParameterTemplate.self, at: app.executable, args: request) }
            }
        }.disabled(app.busy)
    }

    private func save(_ value: ParameterTemplate) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "LocalBench-" + value.runtime + ".json"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do { try Data(value.text.utf8).write(to: url, options: .atomic) }
        catch { app.notice = error.localizedDescription }
    }

    private func retest(_ row: TuningOption) {
        var args = row.retestArguments
        if row.backend == "gguf" || row.backend == "mlx" {
            let panel = NSOpenPanel()
            panel.canChooseDirectories = row.backend == "mlx"
            panel.canChooseFiles = row.backend == "gguf"
            panel.message = row.model
            guard panel.runModal() == .OK, let url = panel.url else { return }
            args += ["--model", url.path]
        } else if !["demo", "ollama"].contains(row.backend) {
            guard app.labDraft.backend.rawValue == row.backend, app.labDraft.endpointError == nil else {
                app.notice = tr("请在实验室重新选择原服务地址。", "Reselect the original service in Lab.")
                return
            }
            args += ["--url", app.labDraft.endpoint]
        }
        let request = args
        app.perform {
            verifying = true
            verification = nil
            defer { verifying = false }
            verification = try await app.cli.query(RetestResult.self, at: app.executable, args: request)
            try await app.readLabHistory()
        }
    }
}

@MainActor
struct PerformanceDoctorPanel: View {
    @EnvironmentObject private var app: Workspace
    @State private var runs = ""
    @State private var report: PerformanceDiagnosis?
    @State private var limit = 24

    var body: some View {
        Panel(tr("性能医生", "Performance Doctor"), icon: "stethoscope") {
            HStack {
                TextField(tr("运行编号，默认最近 64 次完整实测", "Run IDs, default last 64 complete real runs"), text: $runs)
                    .textFieldStyle(.roundedBorder)
                Button(tr("分析", "Analyze"), action: diagnose).buttonStyle(.borderedProminent)
            }
            if let value = report {
                HStack {
                    Metric(tr("分析行数", "Rows checked"), String(value.checked))
                    Metric(tr("有遥测", "Monitored"), String(value.monitored))
                    Metric(tr("同配置对照", "Peer cohorts"), String(value.peerMatches))
                }
                Text(value.caveat).foregroundStyle(.secondary)
                if value.findings.isEmpty {
                    Text(tr("尚无可报告的诊断结果", "No diagnostic findings available"))
                }
                ForEach(Array(value.findings.prefix(limit))) { item in
                    Divider()
                    HStack {
                        Image(systemName: item.level == "info" ? "info.circle" : "exclamationmark.triangle")
                            .foregroundStyle(item.level == "high" ? Color.red : item.level == "info" ? Color.teal : Color.orange)
                        Text(item.evidence).monospacedDigit().bold()
                        Spacer()
                        Button(tr("查看报告", "View report")) {
                            app.page = .lab
                            app.showLabReport(item.run)
                        }
                    }
                    Text(item.action)
                    Text([item.model, item.source, item.run, item.row.map { "#" + String($0) } ?? ""].joined(separator: " · "))
                        .font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                }
                if value.findings.count > limit { Button(tr("显示更多", "Show more")) { limit += 24 } }
            }
        }.disabled(app.busy).onAppear { if report == nil { diagnose() } }
    }

    private func diagnose() {
        let request = ["performance-doctor", "--language", app.language] + (runs.isEmpty ? [] : ["--runs", runs])
        app.perform {
            report = try await app.cli.query(PerformanceDiagnosis.self, at: app.executable, args: request)
            limit = 24
        }
    }
}
