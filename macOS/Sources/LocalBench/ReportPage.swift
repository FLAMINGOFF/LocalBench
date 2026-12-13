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
                    Text(tr("测试报告", "Test report")).font(.largeTitle.bold())
                    Spacer()
                    Button(tr("打开离线 HTML", "Open offline HTML")) { app.showHTML() }
                    Button(tr("导出 HTML 与 JSON", "Export HTML & JSON")) { app.exportReport(report.run) }
                }
                Text("\(label(report.status)) · \(report.run)")
                    .font(.callout.monospaced()).textSelection(.enabled)
                if let parent = report.parent {
                    Button(tr("查看关联运行　", "View related run ") + parent) { app.openReport(parent) }.buttonStyle(.link)
                }
                if report.synthetic {
                    Label(tr("合成回放，不能作为本机实测结果", "Synthetic replay. These results do not reflect this Mac."), systemImage: "info.circle.fill")
                        .foregroundStyle(.orange)
                }
                if let reason = report.reason, !reason.isEmpty { Text(reason) }
                ForEach(report.configs.keys.sorted(), id: \.self) { side in
                    if let value = report.configs[side] {
                        SummaryCard(side: side, result: value)
                    }
                }
                if !report.recommendations.isEmpty {
                    Panel(tr("选择建议", "Recommendations"), icon: "list.bullet.rectangle") {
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
        Panel(tr("后续操作", "Next steps"), icon: "arrow.clockwise") {
            HStack {
                Button(tr("原样复测", "Repeat")) {
                    app.repeatRun(report.run, seed: nil, calibrate: calibrate)
                }
                Button(tr("换种子复测", "Repeat with a new seed")) {
                    app.repeatRun(report.run, seed: UInt32.random(in: 0...2_147_483_647),
                                  calibrate: calibrate)
                }
                if ["paused", "interrupted", "running", "incomplete"].contains(report.status) {
                    Button(tr("恢复未派发任务", "Resume pending tasks")) { app.resume(report.run, calibrate: calibrate) }
                }
                Spacer()
                Toggle(tr("允许前台校准", "Allow foreground calibration"), isOn: $calibrate)
            }
            Text(tr("复测会重新预检并独立保存。恢复时跳过已提交题，保留中断记录，短测和持续验证整轮重开。", "Repeats run preflight again and save separately. Resume skips submitted items, keeps interruptions and restarts short and endurance rounds."))
                .font(.caption).foregroundStyle(.secondary)
        }
    }

    private var evidence: some View {
        let groups = report.paired(phase)
        let keys = groups.keys.sorted().filter { key in
            !differentOnly || Set((groups[key] ?? []).map(\.status)).count > 1
        }
        return Panel(tr("按题复核", "Item review"), icon: "text.magnifyingglass") {
            HStack {
                Picker(tr("场景", "Scenario"), selection: $phase) {
                    ForEach(phases, id: \.self) { key in Text(label(key)).tag(key) }
                }.fixedSize()
                if report.configs.count > 1 {
                    Toggle(tr("只看判定不同的题", "Show differing verdicts only"), isOn: $differentOnly)
                }
                Spacer()
                Text(tr("\(keys.count) 组", "\(keys.count) groups")).foregroundStyle(.secondary)
            }
            if phase == "soak" || phase == "retrieval" {
                Text(tr("相同题号的填充长度可能不同。仅在题目摘要一致时视为同文。", "The same ID may use different padding. Compare text only when prompt digests match."))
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
                Metric(tr("启动至首段正文", "Launch to first text"), seconds(result.first.ttftS),
                       tr("短题等待 ", "Short TTFT ") + seconds(result.short.ttftS))
                Metric(tr("连续检索通过", "Continuous retrieval"), result.continuousContext.map { tr("至 \($0 / 1024)K", "Up to \($0 / 1024)K") } ?? "—",
                       tr("从 8K 起", "From 8K"))
                Metric(tr("稳定性", "Stability"), label(result.soak.status), soakDetail)
                Metric(tr("中文首答", "Chinese first answer"), score(result.zh), "Python " + score(result.python))
            }
            if let goals = result.goals, goals.status != "unset" {
                Text(tr("硬指标 · \(label(goals.status))　\((goals.reasons ?? []).joined(separator: "，"))", "Targets · \(label(goals.status)) \((goals.reasons ?? []).joined(separator: ", "))"))
            }
            ForEach(result.soak.reasons ?? [], id: \.self) { note in
                Text(note).font(.callout).foregroundStyle(.secondary)
            }
            if !result.retrieval.isEmpty {
                DisclosureGroup(tr("各档检索记录", "Retrieval by context")) {
                    ForEach(result.retrieval.keys.sorted(by: shorter), id: \.self) { key in
                        if let tier = result.retrieval[key] {
                            HStack {
                                Text("\((Int(key) ?? 0) / 1024)K · \(label(tier.status))")
                                Text((tier.reasons ?? []).joined(separator: "，")).foregroundStyle(.secondary)
                                Spacer()
                                Text(tr("答对 \(tier.passed ?? 0) / 已判 \(tier.judged ?? 0)", "Correct \(tier.passed ?? 0) / Graded \(tier.judged ?? 0)"))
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
        return tr("正确 \(test.passed ?? 0)/\(test.judged ?? 0) · 窗口内完成 \(test.completed ?? 0)", "Correct \(test.passed ?? 0)/\(test.judged ?? 0) · In window \(test.completed ?? 0)")
    }

    private func score(_ test: Score) -> String {
        if test.status == "untested" { return tr("未测", "Untested") }
        let detail = test.status == "complete" ? "" : tr("（已判 \(test.judged)）", "(graded \(test.judged))")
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
                        Text(tr("字段差异　", "Field differences ") + fields.joined(separator: "、"))
                    }
                    if let length = row.length { Text(tr("输入长度　", "Input length ") + label(length)) }
                    if let metrics = row.metrics {
                        Text(tr("正文等待 \(seconds(metrics.ttftS)) · 整题 \(seconds(metrics.totalS))", "TTFT \(seconds(metrics.ttftS)) · Total \(seconds(metrics.totalS))"))
                    }
                    if let digest = row.promptDigest {
                        Text(tr("题目摘要　", "Prompt digest ") + digest).font(.caption.monospaced()).textSelection(.enabled)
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
