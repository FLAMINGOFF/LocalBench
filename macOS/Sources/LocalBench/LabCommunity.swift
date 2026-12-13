import AppKit
import BenchCore
import SwiftUI
import UniformTypeIdentifiers

extension Workspace {
    func readCommunity(_ request: CommunityRequest, completion: @escaping (CommunityBoard) -> Void) {
        perform { [self] in
            let board = try await cli.query(CommunityBoard.self, at: executable, args: request.arguments)
            completion(board)
        }
    }

    func prepareCommunityShare(row: Int, completion: @escaping (CommunityExport) -> Void) {
        guard !labImported, let report = labReport, report.communityRows.contains(row) else { return }
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.json]
        panel.nameFieldStringValue = "LocalBench-benchmark.json"
        panel.prompt = "保存并预览"
        guard panel.runModal() == .OK, let file = panel.url,
              let args = report.communityExport(row: row, to: file) else { return }
        perform { [self] in
            let result = try await cli.query(CommunityExport.self, at: executable, args: args)
            completion(result)
        }
    }
}

@MainActor
struct LabCommunity: View {
    @EnvironmentObject private var app: Workspace
    @State private var board: CommunityBoard?
    @State private var search = ""
    @State private var cohort = ""
    @State private var selection = 0
    @State private var review: CommunityExport?
    @State private var syncPrompt = false
    @State private var feedback: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    Label("社区榜单", systemImage: "trophy.fill")
                        .font(.title2.bold())
                    Spacer()
                    Button { importResults() } label: {
                        Label("导入成绩", systemImage: "square.and.arrow.down")
                    }
                    Button { syncPrompt = true } label: {
                        Label("从 GitHub 同步", systemImage: "arrow.triangle.2.circlepath")
                    }
                }
                sharing
                leaderboard
            }
            .padding(22)
            .disabled(app.busy)
        }
        .onAppear { load(.local) }
        .alert("从 GitHub 读取公开成绩？", isPresented: $syncPrompt) {
            Button("取消", role: .cancel) {}
            Button("同步榜单") { load(.sync) }
        } message: {
            Text("本次将连接 GitHub API，读取 FLAMINGOFF/LocalBench 的公开 Issues。不会上传本机成绩。")
        }
        .sheet(item: $review) { item in
            CommunityReview(export: item)
        }
    }

    private func load(_ request: CommunityRequest) {
        app.readCommunity(request) { result in
            board = result
            if !result.entries.contains(where: { $0.cohort == cohort }) {
                cohort = result.cohorts.first?.cohort ?? ""
            }
            if case .local = request { return }
            search = ""
            feedback = "本次导入 \(result.imported) 条，跳过 \(result.rejected) 条"
        }
    }

    private func importResults() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json]
        panel.prompt = "导入社区成绩"
        guard panel.runModal() == .OK, let file = panel.url else { return }
        load(.load(file))
    }

    private var sharing: some View {
        Panel("分享本机成绩", icon: "square.and.arrow.up") {
            if !app.labImported, let report = app.labReport,
               let first = report.communityRows.first {
                let index = report.communityRows.contains(selection) ? selection : first
                HStack(spacing: 12) {
                    Picker("成绩", selection: Binding(get: { index }, set: { selection = $0 })) {
                        ForEach(report.communityRows, id: \.self) { i in
                            Text("\(i + 1) · \(report.rows[i].model)").tag(i)
                        }
                    }
                    .labelsHidden()
                    Text(labDate(report.created)).font(.caption).foregroundStyle(.secondary)
                    Button("保存并预览…") {
                        app.prepareCommunityShare(row: index) { review = $0 }
                    }
                    .buttonStyle(.borderedProminent)
                }
                Text("先将一条成绩保存为本地 JSON，再决定是否将内容带到 GitHub。")
                    .font(.callout).foregroundStyle(.secondary)
            } else {
                HStack(spacing: 16) {
                    Text("在本地历史中选择已完成的实机推理性能评测。合成回放、导入报告和缺少指标的结果无法提交。")
                        .font(.callout).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    Button("选择本地记录") { app.labTab = .history }
                }
            }
        }
    }

    private var leaderboard: some View {
        Panel("推理性能", icon: "chart.bar.fill") {
            if let board {
                if let feedback {
                    Label(feedback, systemImage: "checkmark.circle").foregroundStyle(.secondary)
                }
                if board.entries.isEmpty {
                    VStack(spacing: 12) {
                        Image(systemName: "chart.bar.xaxis")
                            .font(.system(size: 34)).foregroundStyle(.teal)
                        Text("还没有社区成绩").font(.headline)
                        Text("导入社区成绩 JSON，或手动同步公开榜单。打开此页只读取本机记录。")
                            .font(.callout).foregroundStyle(.secondary)
                            .multilineTextAlignment(.center)
                    }
                    .padding(.vertical, 38).frame(maxWidth: .infinity)
                } else {
                    results(board)
                }
                Divider()
                Text(board.caveat).font(.caption).foregroundStyle(.secondary)
            } else if !app.busy {
                Button("重新读取本地榜单") { load(.local) }
            }
        }
    }

    @ViewBuilder
    private func results(_ board: CommunityBoard) -> some View {
        let entries = board.results(cohort: cohort, search: search)
        HStack(spacing: 12) {
            Picker("同组条件", selection: $cohort) {
                ForEach(board.cohorts) { item in
                    Text(item.cohortLabel).tag(item.cohort)
                }
            }
            .labelsHidden().accessibilityLabel("同组条件")
            TextField("搜索模型、芯片或入口", text: $search)
                .textFieldStyle(.roundedBorder).frame(maxWidth: 200)
        }
        Text("按同组平均生成速度排名 · \(entries.count) 条记录 · 搜索保留原排名")
            .font(.caption).foregroundStyle(.secondary)
        if entries.isEmpty {
            Button("没有匹配项，清除搜索条件") { search = "" }.buttonStyle(.link)
        } else {
            LazyVStack(spacing: 0) {
                ForEach(entries) { item in
                    Divider()
                    CommunityResultRow(entry: item)
                }
            }
        }
    }
}

@MainActor
private struct CommunityResultRow: View {
    let entry: CommunityEntry

    var body: some View {
        HStack(spacing: 14) {
            Text(entry.rank.map { "#\($0)" } ?? "—")
                .font(.system(.headline, design: .rounded)).monospacedDigit()
                .foregroundStyle(entry.rank == 1 ? Color.teal : Color.secondary)
                .frame(minWidth: 36, minHeight: 32)
                .background(Color.teal.opacity(entry.rank == 1 ? 0.13 : 0.05),
                            in: RoundedRectangle(cornerRadius: 8))
            VStack(alignment: .leading, spacing: 4) {
                Text(entry.model).font(.headline).lineLimit(2)
                    .textSelection(.enabled).help(entry.model)
                if entry.memoryGib > 0 {
                    Text("\(entry.chip) · \(entry.memoryGib) GiB")
                } else {
                    Text("硬件未核实").foregroundStyle(.secondary)
                }
                Text("\(labBackend(entry.backend)) · v\(entry.version)")
                    .font(.caption).foregroundStyle(.secondary)
            }.frame(maxWidth: .infinity, alignment: .leading)
            VStack(alignment: .trailing, spacing: 4) {
                Text(String(format: "%.2f token/s", entry.generationTps))
                    .font(.system(.title3, design: .rounded).weight(.semibold))
                    .foregroundStyle(.teal)
                Text("首段 \(seconds(entry.ttftS)) · 整题 \(seconds(entry.totalS))")
                    .font(.caption).foregroundStyle(.secondary)
            }.monospacedDigit().fixedSize()
            Group {
                if let url = entry.issueURL {
                    Link("来源 ↗", destination: url).help("在浏览器中打开公开 Issue")
                } else {
                    Text("本地").foregroundStyle(.secondary)
                }
            }.font(.caption).frame(width: 48)
        }
        .padding(.vertical, 13)
    }
}

@MainActor
private struct CommunityReview: View {
    @Environment(\.dismiss) private var dismiss
    @State private var consent = false
    @State private var openFailed = false
    let export: CommunityExport

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Label("核对分享内容", systemImage: "doc.text.magnifyingglass").font(.title2.bold())
            Text("成绩已保存到本机，尚未发送。").foregroundStyle(.secondary)
            Text(export.path).font(.caption).textSelection(.enabled)
            if let draft = export.draft {
                Text("FLAMINGOFF / LocalBench · GitHub Issues").font(.headline)
                ScrollView {
                    Text(verbatim: draft.title + "\n\n" + draft.body)
                        .font(.system(.callout, design: .monospaced))
                        .textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(height: 190).padding(12)
                .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 10))
                Text("打开链接即会把以上内容发送给 GitHub，并可能留在浏览器历史中。请在网页上复核后手动提交。提交后，成绩和 GitHub 账号将公开显示。")
                    .fixedSize(horizontal: false, vertical: true)
                Toggle("我已核对内容，同意将以上信息发送到 GitHub", isOn: $consent)
                if openFailed { Text("浏览器未能打开，请检查默认浏览器设置。").foregroundStyle(.orange) }
                HStack {
                    Spacer()
                    Button("仅保存本地") { dismiss() }.keyboardShortcut(.cancelAction)
                    Button("前往 GitHub 填写 Issue") {
                        guard consent else { return }
                        if NSWorkspace.shared.open(draft.destination) { dismiss() }
                        else { openFailed = true }
                    }
                    .buttonStyle(.borderedProminent).disabled(!consent)
                }
            } else {
                Text("无法核实预填链接与成绩是否一致，仅保留本地文件。").foregroundStyle(.orange)
                Button("关闭") { dismiss() }.keyboardShortcut(.cancelAction)
            }
        }
        .padding(24).frame(width: 590, alignment: .leading)
    }
}
