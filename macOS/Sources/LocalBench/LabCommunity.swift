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

    func prepareCommunityShare(row: Int, signingKey: URL? = nil, completion: @escaping (CommunityExport) -> Void) {
        guard !labImported, !labCombined, let report = labReport, report.communityRows.contains(row) else { return }
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.json]
        panel.nameFieldStringValue = "LocalBench-benchmark.json"
        panel.prompt = tr("保存并预览", "Save and preview")
        guard panel.runModal() == .OK, let file = panel.url,
              let args = report.communityExport(row: row, to: file, signingKey: signingKey) else { return }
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
    @State private var signingKey: URL?
    @State private var feedback: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    Label(tr("社区榜单", "Community"), systemImage: "trophy.fill")
                        .font(.title2.bold())
                    Spacer()
                    Button { importResults() } label: {
                        Label(tr("导入成绩", "Import results"), systemImage: "square.and.arrow.down")
                    }
                    Button { syncPrompt = true } label: {
                        Label(tr("从 GitHub 同步", "Sync from GitHub"), systemImage: "arrow.triangle.2.circlepath")
                    }
                }
                sharing
                leaderboard
            }
            .padding(22)
            .disabled(app.busy)
        }
        .onAppear { load(.local) }
        .alert(tr("从 GitHub 读取公开成绩？", "Read public results from GitHub?"), isPresented: $syncPrompt) {
            Button(tr("取消", "Cancel"), role: .cancel) {}
            Button(tr("同步榜单", "Sync leaderboard")) { load(.sync) }
        } message: {
            Text(tr("本次将连接 GitHub API，读取 FLAMINGOFF/LocalBench 的公开 Issues。不会上传本机成绩。", "Connect to the GitHub API to read public FLAMINGOFF/LocalBench issues. Local results stay on this Mac."))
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
            feedback = String(format: tr("本次导入 %ld 条，跳过 %ld 条", "Imported %ld, skipped %ld"),
                              result.imported, result.rejected)
        }
    }

    private func importResults() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json]
        panel.prompt = tr("导入社区成绩", "Import community results")
        guard panel.runModal() == .OK, let file = panel.url else { return }
        load(.load(file))
    }

    private var signing: some View {
        HStack {
            Button(tr("选择 Ed25519 私钥…", "Choose Ed25519 key…")) {
                let panel = NSOpenPanel()
                panel.allowsMultipleSelection = false
                panel.message = tr("选择仅自己可读的 PEM 私钥。签名只在本机完成。", "Choose a private PEM file readable only by you. Signing runs locally.")
                if panel.runModal() == .OK { signingKey = panel.url }
            }
            if let signingKey {
                Text(verbatim: signingKey.lastPathComponent).lineLimit(1)
                Button(tr("取消签名", "Remove key")) { self.signingKey = nil }
            } else {
                Text(tr("默认不签名。签名时会附上可关联多次提交的公钥。", "Signing is optional. The public key can link multiple submissions."))
            }
        }.font(.caption).foregroundStyle(.secondary)
    }

    private var sharing: some View {
        Panel(tr("分享本机成绩", "Share a local result"), icon: "square.and.arrow.up") {
            if !app.labImported, !app.labCombined, let report = app.labReport,
               let first = report.communityRows.first {
                let index = report.communityRows.contains(selection) ? selection : first
                HStack(spacing: 12) {
                    Picker(tr("成绩", "Result"), selection: Binding(get: { index }, set: { selection = $0 })) {
                        ForEach(report.communityRows, id: \.self) { i in
                            Text("\(i + 1) · \(report.rows[i].model)").tag(i)
                        }
                    }
                    .labelsHidden()
                    Text(labDate(report.created)).font(.caption).foregroundStyle(.secondary)
                    Button(tr("保存并预览…", "Save and preview…")) {
                        app.prepareCommunityShare(row: index, signingKey: signingKey) {
                            review = $0
                            signingKey = nil
                        }
                    }
                    .buttonStyle(.borderedProminent)
                }
                signing
                Text(tr("先将一条成绩保存为本地 JSON，再决定是否将内容带到 GitHub。", "Save a JSON file on this Mac, then decide whether to share it with GitHub."))
                    .font(.callout).foregroundStyle(.secondary)
            } else {
                HStack(spacing: 16) {
                    Text(tr("在本地历史中选择已完成的实机推理性能评测。合成回放、导入报告和缺少指标的结果无法提交。", "Select a completed local inference run. Synthetic, imported or incomplete results are ineligible."))
                        .font(.callout).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    Button(tr("选择本地记录", "Choose a local run")) { app.labTab = .history }
                }
            }
        }
    }

    private var leaderboard: some View {
        Panel(tr("推理性能", "Inference"), icon: "chart.bar.fill") {
            if let board {
                if let feedback {
                    Label(feedback, systemImage: "checkmark.circle").foregroundStyle(.secondary)
                }
                if board.entries.isEmpty {
                    VStack(spacing: 12) {
                        Image(systemName: "chart.bar.xaxis")
                            .font(.system(size: 34)).foregroundStyle(.teal)
                        Text(tr("还没有社区成绩", "No community results yet")).font(.headline)
                        Text(tr("导入社区成绩 JSON，或手动同步公开榜单。打开此页只读取本机记录。", "Import a community JSON file or sync the public leaderboard. Opening this page only reads local data."))
                            .font(.callout).foregroundStyle(.secondary)
                            .multilineTextAlignment(.center)
                    }
                    .padding(.vertical, 38).frame(maxWidth: .infinity)
                } else {
                    results(board)
                }
                Divider()
                Text(tr(board.caveat, "Self-reported results. A signature authenticates content. Measurements still need review. Legacy, flagged and unmatched entries are unranked.")).font(.caption).foregroundStyle(.secondary)
            } else if !app.busy {
                Button(tr("重新读取本地榜单", "Reload local leaderboard")) { load(.local) }
            }
        }
    }

    @ViewBuilder
    private func results(_ board: CommunityBoard) -> some View {
        let groups: [CommunityEntry] = board.cohorts
        let entries: [CommunityEntry] = board.results(cohort: cohort, search: search)
        filters(groups)
        if let group = groups.first(where: { $0.cohort == cohort }) {
            groupDetails(group)
        }
        rankedRows(entries)
    }

    private func groupTitle(_ item: CommunityEntry) -> String {
        let backend = labBackend(item.backend)
        let identifier = String(item.cohort.prefix(6))
        return "\(item.model) · \(backend) · \(identifier)"
    }

    private func filters(_ groups: [CommunityEntry]) -> some View {
        let title = tr("同组条件", "Comparison group")
        return HStack(spacing: 12) {
            Picker(title, selection: $cohort) {
                ForEach(groups) { item in
                    Text(verbatim: groupTitle(item)).tag(item.cohort)
                }
            }
            .labelsHidden().accessibilityLabel(Text(verbatim: title))
            TextField(tr("搜索模型、芯片或入口", "Search model, chip or backend"), text: $search)
                .textFieldStyle(.roundedBorder).frame(maxWidth: 200)
        }
    }

    private func digestLabel(_ group: CommunityEntry) -> String? {
        guard let model = group.modelDigest, let engine = group.engineDigest else { return nil }
        let modelTitle = tr("模型", "Model")
        let engineTitle = tr("引擎", "Engine")
        let modelID = String(model.prefix(12))
        let engineID = String(engine.prefix(12))
        return "\(modelTitle) \(modelID) · \(engineTitle) \(engineID)"
    }

    private func observedLabel(_ group: CommunityEntry) -> String? {
        guard let observed = group.observed else { return nil }
        guard let quantization = group.quantization else { return observed }
        return "\(quantization) · \(observed)"
    }

    private func groupDetails(_ group: CommunityEntry) -> some View {
        let digest = digestLabel(group)
        let observed = observedLabel(group)
        return VStack(alignment: .leading, spacing: 4) {
            Text(verbatim: group.cohortLabel)
            if let digest {
                Text(verbatim: digest).textSelection(.enabled)
            }
            if let observed {
                Text(verbatim: observed)
            }
        }.font(.caption).foregroundStyle(.secondary)
    }

    @ViewBuilder
    private func rankedRows(_ entries: [CommunityEntry]) -> some View {
        let count = entries.count
        let subtitle = String(format: tr("按同组平均生成速度排名 · %ld 条记录 · 搜索保留原排名",
                                         "Ranked by average generation speed within this group · %ld results · Search preserves ranks"), count)
        Text(verbatim: subtitle).font(.caption).foregroundStyle(.secondary)
        if entries.isEmpty {
            Button(tr("没有匹配项，清除搜索条件", "No matches. Clear search")) { search = "" }.buttonStyle(.link)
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

    private func flagLabel(_ code: String) -> String {
        switch code {
        case "timing_mismatch": return tr("计时不一致", "Inconsistent timing")
        case "cohort_outlier": return tr("组内离群值", "Group outlier")
        case "extreme_rate": return tr("异常速度", "Extreme speed")
        default: return code
        }
    }

    var body: some View {
        HStack(spacing: 14) {
            Text(entry.rank.map { "#\($0)" } ?? tr("未排名", "Unranked"))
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
                    Text(tr("硬件未核实", "Hardware unverified")).foregroundStyle(.secondary)
                }
                Text("\(labBackend(entry.backend)) · v\(entry.version)")
                    .font(.caption).foregroundStyle(.secondary)
                Text(entry.reviewLabel)
                    .font(.caption).foregroundStyle(entry.review == "flagged" ? Color.orange : Color.secondary)
                if let flags = entry.flags, !flags.isEmpty {
                    Text(verbatim: flags.map(flagLabel).joined(separator: ", ")).font(.caption).foregroundStyle(.orange)
                }
                if let observed = entry.observed {
                    Text(observed).font(.caption).foregroundStyle(.secondary)
                }
            }.frame(maxWidth: .infinity, alignment: .leading)
            VStack(alignment: .trailing, spacing: 4) {
                Text(String(format: "%.2f token/s", entry.generationTps))
                    .font(.system(.title3, design: .rounded).weight(.semibold))
                    .foregroundStyle(.teal)
                Text(String(format: tr("首段 %@ · 整题 %@", "TTFT %@ · Total %@"),
                            seconds(entry.ttftS), seconds(entry.totalS)))
                    .font(.caption).foregroundStyle(.secondary)
            }.monospacedDigit().fixedSize()
            Group {
                if let url = entry.issueURL {
                    Link(tr("来源 ↗", "Issue ↗"), destination: url).help(tr("在浏览器中打开公开 Issue", "Open public issue in browser"))
                } else {
                    Text(tr("本地", "Local")).foregroundStyle(.secondary)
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
            Label(tr("核对分享内容", "Review shared data"), systemImage: "doc.text.magnifyingglass").font(.title2.bold())
            Text(tr("成绩已保存到本机，尚未发送。", "Saved locally. Nothing has been sent.")).foregroundStyle(.secondary)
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
                Text(tr("打开链接即会把以上内容发送给 GitHub，并可能留在浏览器历史中。请在网页上复核后手动提交。提交后，成绩和 GitHub 账号将公开显示。", "Opening this link sends the above data to GitHub and may save it in browser history. Review and submit on GitHub to publish your result and GitHub username."))
                    .fixedSize(horizontal: false, vertical: true)
                Toggle(tr("我已核对内容，同意将以上信息发送到 GitHub", "I have reviewed the information and agree to send it to GitHub."), isOn: $consent)
                if openFailed { Text(tr("浏览器未能打开，请检查默认浏览器设置。", "Unable to open your browser. Check the default browser setting.")).foregroundStyle(.orange) }
                HStack {
                    Spacer()
                    Button(tr("仅保存本地", "Keep local")) { dismiss() }.keyboardShortcut(.cancelAction)
                    Button(tr("前往 GitHub 填写 Issue", "Open GitHub draft")) {
                        guard consent else { return }
                        if NSWorkspace.shared.open(draft.destination) { dismiss() }
                        else { openFailed = true }
                    }
                    .buttonStyle(.borderedProminent).disabled(!consent)
                }
            } else {
                Text(tr("无法核实预填链接与成绩是否一致，仅保留本地文件。", "Could not verify the draft against this result. The local file is still available.")).foregroundStyle(.orange)
                Button(tr("关闭", "Close")) { dismiss() }.keyboardShortcut(.cancelAction)
            }
        }
        .padding(24).frame(width: 590, alignment: .leading)
    }
}
