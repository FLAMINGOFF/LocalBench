import BenchCore
import SwiftUI

@MainActor
struct ReportPage: View {
    @EnvironmentObject var app: Workspace
    let report: Report
    @State private var phase = "zh"
    @State private var differentOnly = false
    @State private var calibrate = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    Text("测试报告").font(.largeTitle.bold())
                    Spacer()
                    Button("打开离线 HTML") { app.showHTML() }
                    Button("导出 HTML 与 JSON") { app.exportReport(report.run) }
                }
                Text("\(label(report.status)) · \(report.run)")
                    .font(.callout.monospaced()).textSelection(.enabled)
                if let parent = report.parent {
                    Button("查看关联运行　" + parent) { app.openReport(parent) }.buttonStyle(.link)
                }
                if report.synthetic {
                    Label("合成回放，不能作为本机实测结果", systemImage: "info.circle.fill")
                        .foregroundStyle(.orange)
                }
                if let reason = report.reason, !reason.isEmpty { Text(reason) }
                ForEach(report.configs.keys.sorted(), id: \.self) { side in
                    if let value = report.configs[side] {
                        SummaryCard(side: side, result: value)
                    }
                }
                if !report.recommendations.isEmpty {
                    Panel("选择建议", icon: "list.bullet.rectangle") {
                        ForEach(report.recommendations, id: \.self) { note in Text(note) }
                    }
                }
                replay
                if !report.attempts.isEmpty { evidence }
            }.padding(24).disabled(app.busy)
        }
        .onAppear { phase = phases.contains("zh") ? "zh" : phases.first ?? "" }
    }

    private var phases: [String] {
        ["first", "warmup", "short", "zh", "python", "retrieval", "document", "soak"].filter { key in
            report.attempts.contains { $0.phase == key }
        }
    }

    private var replay: some View {
        Panel("后续操作", icon: "arrow.clockwise") {
            HStack {
                Button("原样复测") {
                    app.repeatRun(report.run, seed: nil, calibrate: calibrate)
                }
                Button("换种子复测") {
                    app.repeatRun(report.run, seed: UInt32.random(in: 0...2_147_483_647),
                                  calibrate: calibrate)
                }
                if ["paused", "interrupted", "running", "incomplete"].contains(report.status) {
                    Button("恢复未派发任务") { app.resume(report.run, calibrate: calibrate) }
                }
                Spacer()
                Toggle("允许前台校准", isOn: $calibrate)
            }
            Text("复测会重新预检并独立保存。恢复时跳过已提交题，保留中断记录，短测和持续验证整轮重开。")
                .font(.caption).foregroundStyle(.secondary)
        }
    }

    private var evidence: some View {
        let groups = report.paired(phase)
        let keys = groups.keys.sorted().filter { key in
            !differentOnly || Set((groups[key] ?? []).map(\.status)).count > 1
        }
        return Panel("按题复核", icon: "text.magnifyingglass") {
            HStack {
                Picker("场景", selection: $phase) {
                    ForEach(phases, id: \.self) { key in Text(label(key)).tag(key) }
                }.fixedSize()
                if report.configs.count > 1 {
                    Toggle("只看判定不同的题", isOn: $differentOnly)
                }
                Spacer()
                Text("\(keys.count) 组").foregroundStyle(.secondary)
            }
            if phase == "soak" || phase == "retrieval" {
                Text("相同题号的填充长度可能不同。仅在题目摘要一致时视为同文。")
                    .font(.caption).foregroundStyle(.secondary)
            }
            LazyVStack(alignment: .leading, spacing: 10) {
                ForEach(keys, id: \.self) { key in
                    if let rows = groups[key] {
                        EvidenceRow(title: key, rows: rows.sorted { $0.config < $1.config })
                    }
                }
            }
        }
    }
}

@MainActor
private struct SummaryCard: View {
    let side: String
    let result: ConfigSummary

    var body: some View {
        Panel(side + " · " + result.name, icon: "chart.bar") {
            HStack(alignment: .top, spacing: 12) {
                Metric("启动至首段正文", seconds(result.first.ttftS),
                       "短题等待 " + seconds(result.short.ttftS))
                Metric("连续检索通过", result.continuousContext.map { "至 \($0 / 1024)K" } ?? "—",
                       "从 8K 起")
                Metric("稳定性", label(result.soak.status), soakDetail)
                Metric("中文首答", score(result.zh), "Python " + score(result.python))
            }
            if let goals = result.goals, goals.status != "unset" {
                Text("硬指标 · \(label(goals.status))　\((goals.reasons ?? []).joined(separator: "，"))")
            }
            ForEach(result.soak.reasons ?? [], id: \.self) { note in
                Text(note).font(.callout).foregroundStyle(.secondary)
            }
            if !result.retrieval.isEmpty {
                DisclosureGroup("各档检索记录") {
                    ForEach(result.retrieval.keys.sorted(by: shorter), id: \.self) { key in
                        if let tier = result.retrieval[key] {
                            HStack {
                                Text("\((Int(key) ?? 0) / 1024)K · \(label(tier.status))")
                                Text((tier.reasons ?? []).joined(separator: "，")).foregroundStyle(.secondary)
                                Spacer()
                                Text("答对 \(tier.passed ?? 0) / 已判 \(tier.judged ?? 0)")
                            }
                        }
                    }
                }
            }
        }
    }

    private func shorter(_ a: String, _ b: String) -> Bool { (Int(a) ?? 0) < (Int(b) ?? 0) }

    private var soakDetail: String? {
        let test = result.soak
        if test.status == "untested" { return nil }
        return "正确 \(test.passed ?? 0)/\(test.judged ?? 0) · 窗口内完成 \(test.completed ?? 0)"
    }

    private func score(_ test: Score) -> String {
        if test.status == "untested" { return "未测" }
        let detail = test.status == "complete" ? "" : "（已判 \(test.judged)）"
        return "\(test.passed) / \(test.planned)" + detail
    }
}

@MainActor
private struct EvidenceRow: View {
    let title: String
    let rows: [Attempt]

    var body: some View {
        DisclosureGroup {
            ForEach(rows.indices, id: \.self) { index in
                let row = rows[index]
                VStack(alignment: .leading, spacing: 4) {
                    Text("\(row.config) · \(label(row.status)) · \(row.reason ?? "—")")
                    if let fields = row.fields, !fields.isEmpty {
                        Text("字段差异　" + fields.joined(separator: "、"))
                    }
                    if let length = row.length { Text("输入长度　" + label(length)) }
                    if let metrics = row.metrics {
                        Text("正文等待 \(seconds(metrics.ttftS)) · 整题 \(seconds(metrics.totalS))")
                    }
                    if let digest = row.promptDigest {
                        Text("题目摘要　" + digest).font(.caption.monospaced()).textSelection(.enabled)
                    }
                }.padding(.vertical, 6).frame(maxWidth: .infinity, alignment: .leading)
            }
        } label: {
            HStack {
                Text(title)
                Spacer()
                Text(rows.map { $0.config + " " + label($0.status) }.joined(separator: "　"))
                    .foregroundStyle(.secondary)
            }
        }
    }
}
