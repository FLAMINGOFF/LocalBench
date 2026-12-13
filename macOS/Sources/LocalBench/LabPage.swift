import BenchCore
import SwiftUI

@MainActor
struct LabPage: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 20) {
                Text(tr("评测实验室", "Benchmark Lab")).font(.title.bold())
                Spacer()
                Picker(tr("实验室", "Lab"), selection: $app.labTab) {
                    ForEach(LabTab.allCases) { tab in Text(tab.title).tag(tab) }
                }
                .pickerStyle(.segmented).labelsHidden()
                .frame(maxWidth: 420).disabled(app.busy)
            }
            .padding(.horizontal, 22).padding(.vertical, 16)
            Divider()
            if app.running {
                LabRunning()
            } else {
                switch app.labTab {
                case .setup: LabSetup()
                case .results:
                    if let report = app.labReport {
                        LabResults(report: report).id(report.run)
                    } else {
                        LabEmptyState(title: tr("尚未选择报告", "No report selected"), hint: tr("完成评测后在这里对比各个模型，也可以打开已有的实验室 JSON。", "Compare finished runs here or open a Lab JSON report."))
                    }
                case .history: LabHistoryPage()
                case .community: LabCommunity()
                }
            }
        }
        .onChange(of: app.labTab) { tab in
            if tab == .history { app.refreshLabHistory() }
        }
    }
}

@MainActor
private struct LabEmptyState: View {
    @EnvironmentObject var app: Workspace
    let title: String
    let hint: String

    var body: some View {
        VStack(spacing: 16) {
            Image(systemName: "chart.bar.xaxis").font(.system(size: 40)).foregroundStyle(.teal)
            Text(title).font(.title2.bold())
            Text(hint).foregroundStyle(.secondary).multilineTextAlignment(.center)
            HStack {
                Button(tr("新建评测", "New run")) { app.labTab = .setup }.buttonStyle(.borderedProminent)
                Button(tr("打开 JSON", "Open JSON")) { app.loadLabReport() }
            }
        }.padding().frame(maxWidth: .infinity, maxHeight: .infinity).disabled(app.busy)
    }
}

@MainActor
private struct LabHistoryPage: View {
    @EnvironmentObject var app: Workspace
    @State private var search = ""
    @State private var hideDemo = false

    private var matches: [LabHistory] {
        app.labHistory.filter { item in
            let values = [item.run, labBackend(item.backend)] + item.models + item.suites.map(labTitle)
            return !(hideDemo && item.synthetic)
                && (search.isEmpty || values.joined(separator: " ").localizedCaseInsensitiveContains(search))
        }
    }

    var body: some View {
        VStack(spacing: 12) {
            HStack {
                TextField(tr("搜索模型、入口、评测或运行编号", "Search by model, backend, suite or run ID"), text: $search).textFieldStyle(.roundedBorder)
                Toggle(tr("隐藏合成数据", "Hide synthetic data"), isOn: $hideDemo)
                Button(tr("打开 JSON", "Open JSON")) { app.loadLabReport() }
                Button { app.refreshLabHistory() } label: {
                    Label(tr("刷新", "Refresh"), systemImage: "arrow.clockwise").labelStyle(.iconOnly)
                }
            }
            if app.labHistory.isEmpty {
                LabEmptyState(title: tr("尚无本地记录", "No local runs yet"), hint: tr("实验室与经典测试的历史分别保存。", "Lab and Classic histories are stored separately."))
            } else if matches.isEmpty {
                Text(tr("没有符合筛选条件的运行。", "No runs match these filters.")).foregroundStyle(.secondary)
                Spacer()
            } else {
                ScrollView {
                    LazyVStack(spacing: 10) {
                        ForEach(matches) { item in
                            Button { app.showLabReport(item.run) } label: {
                                HStack(spacing: 14) {
                                    VStack(alignment: .leading, spacing: 7) {
                                        Text(item.models.joined(separator: "　·　"))
                                            .font(.headline).lineLimit(2).truncationMode(.middle)
                                        Text(item.suites.map(labTitle).joined(separator: "、"))
                                            .foregroundStyle(.secondary).lineLimit(2)
                                        Text(labBackend(item.backend) + "　" + labDate(item.created))
                                            .font(.caption).foregroundStyle(item.synthetic ? Color.orange : Color.secondary)
                                    }
                                    Spacer()
                                    Text(label(item.status))
                                    Image(systemName: "chevron.right").foregroundStyle(.secondary)
                                }
                                .padding(16).background(Color(nsColor: .controlBackgroundColor),
                                                        in: RoundedRectangle(cornerRadius: 12))
                                .contentShape(Rectangle())
                            }.buttonStyle(.plain).help(item.run)
                        }
                    }
                }
            }
        }
        .padding(22).disabled(app.busy)
    }
}

@MainActor
private struct LabRunning: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        let live = app.labLive
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Panel(live.resuming ? tr("继续评测", "Resume") : tr("正在执行 · ", "Running · ") + app.labDraft.backend.title, icon: "waveform.path.ecg") {
                    Text(live.model.isEmpty ? tr("准备模型队列…", "Preparing model queue…") : live.model)
                        .font(.title2.bold()).lineLimit(2).truncationMode(.middle)
                    if !live.resuming && app.labDraft.backend == .demo {
                        Label(tr("合成回放，不代表本机性能。", "Synthetic replay. Results do not reflect this Mac."), systemImage: "info.circle").foregroundStyle(.orange)
                    }
                    if live.total > 0 {
                        ProgressView(value: Double(min(max(0, live.completed), live.total)),
                                     total: Double(live.total))
                    } else {
                        ProgressView().progressViewStyle(.linear)
                    }
                    HStack {
                        Metric(tr("当前评测", "Current test"), live.suite.isEmpty ? tr("准备中", "Preparing") : labTitle(live.suite))
                        Metric(tr("已完成", "Complete"), live.total > 0 ? "\(live.completed) / \(live.total)" : tr("待派发", "Queued"))
                        TimelineView(.periodic(from: .now, by: 1)) { frame in
                            Metric(tr("已用时间", "Elapsed"), duration(frame.date.timeIntervalSince(live.started)))
                        }
                    }
                    if !live.reason.isEmpty { Text(live.reason).textSelection(.enabled) }
                    Text(live.run).font(.caption.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
                    Button(live.stopping ? tr("正在停止…", "Stopping…") : tr("停止评测", "Stop test"), role: .destructive) {
                        app.stopLab()
                    }.disabled(live.stopping)
                }
                LabTelemetryView()
                if !live.resuming {
                    Panel(tr("执行计划", "Run plan"), icon: "list.number") {
                        Text(app.labDraft.models.joined(separator: "  →  ")).textSelection(.enabled)
                        Text(tr("各模型依次执行。只有并发压力评测会同时发送多个请求。", "Models run one at a time. Only the stress suite sends multiple requests at once."))
                            .foregroundStyle(.secondary)
                    }
                }
            }.padding(22)
        }
    }
}
