import BenchCore
import SwiftUI

@MainActor
struct LabPage: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 20) {
                Text("评测实验室").font(.title.bold())
                Spacer()
                Picker("实验室", selection: $app.labTab) {
                    ForEach(LabTab.allCases) { tab in Text(tab.rawValue).tag(tab) }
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
                        LabEmptyState(title: "尚未选择报告", hint: "完成评测后在这里对比各个模型，也可以打开已有的实验室 JSON。")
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
                Button("新建评测") { app.labTab = .setup }.buttonStyle(.borderedProminent)
                Button("打开 JSON") { app.loadLabReport() }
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
                TextField("搜索模型、入口、评测或运行编号", text: $search).textFieldStyle(.roundedBorder)
                Toggle("隐藏合成数据", isOn: $hideDemo)
                Button("打开 JSON") { app.loadLabReport() }
                Button { app.refreshLabHistory() } label: {
                    Label("刷新", systemImage: "arrow.clockwise").labelStyle(.iconOnly)
                }
            }
            if app.labHistory.isEmpty {
                LabEmptyState(title: "尚无本地记录", hint: "实验室与经典测试的历史分别保存。")
            } else if matches.isEmpty {
                Text("没有符合筛选条件的运行。").foregroundStyle(.secondary)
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
                Panel("正在执行 · " + app.labDraft.backend.title, icon: "waveform.path.ecg") {
                    Text(live.model.isEmpty ? "准备模型队列…" : live.model)
                        .font(.title2.bold()).lineLimit(2).truncationMode(.middle)
                    if app.labDraft.backend == .demo {
                        Label("合成回放，不代表本机性能。", systemImage: "info.circle").foregroundStyle(.orange)
                    }
                    if live.total > 0 {
                        ProgressView(value: Double(min(max(0, live.completed), live.total)),
                                     total: Double(live.total))
                    } else {
                        ProgressView().progressViewStyle(.linear)
                    }
                    HStack {
                        Metric("当前评测", live.suite.isEmpty ? "准备中" : labTitle(live.suite))
                        Metric("已完成", live.total > 0 ? "\(live.completed) / \(live.total)" : "待派发")
                        TimelineView(.periodic(from: .now, by: 1)) { frame in
                            Metric("已用时间", duration(frame.date.timeIntervalSince(live.started)))
                        }
                    }
                    if !live.reason.isEmpty { Text(live.reason).textSelection(.enabled) }
                    Text(live.run).font(.caption.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
                    Button(live.stopping ? "正在停止…" : "停止评测", role: .destructive) {
                        app.stopLab()
                    }.disabled(live.stopping)
                }
                Panel("执行计划", icon: "list.number") {
                    Text(app.labDraft.models.joined(separator: "  →  ")).textSelection(.enabled)
                    Text("各模型依次执行。只有并发压力评测会同时发送多个请求。")
                        .foregroundStyle(.secondary)
                }
            }.padding(22)
        }
    }
}
