import BenchCore
import Charts
import SwiftUI

func rate(_ speed: Double) -> String { String(format: "%.2f token/s", speed) }
func gib(_ amount: Double?) -> String {
    guard let amount else { return tr("未知", "Unknown") }
    return String(format: "%.1f GiB", amount)
}

func provenance(_ key: String) -> String {
    switch key {
    case "verified": return tr("已复核", "Verified")
    case "self_reported": return tr("社区自报", "Self-reported")
    case "estimate": return tr("容量估算", "Size estimate")
    case "local": return tr("本机实测", "Measured locally")
    default: return key
    }
}

@MainActor
struct HardwarePage: View {
    @EnvironmentObject var app: Workspace
    @State private var filter = ""
    @State private var search = ""
    @State private var segment = 3

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    Text(tr("Mac AI 体检", "Mac AI checkup")).font(.largeTitle.bold())
                    Spacer()
                    Button(tr("打开社区榜单", "Community leaderboard")) {
                        app.labTab = .community
                        app.page = .lab
                    }
                    Button(tr("刷新", "Refresh")) { app.perform { await app.fetchInsights() } }
                }
                .disabled(app.busy)
                Picker(tr("显示", "View"), selection: $segment) {
                    Text(tr("一键体检", "Checkup")).tag(3)
                    Text(tr("推荐与升级", "Advice & upgrades")).tag(4)
                    Text(tr("硬件数据库", "Hardware")).tag(0)
                    Text(tr("芯片对比", "Chip comparison")).tag(1)
                    Text(tr("历史趋势", "History")).tag(2)
                }.pickerStyle(.segmented).labelsHidden().disabled(app.busy)
                if segment == 3 {
                    CheckupPanel()
                } else if let data = app.insights {
                    HStack {
                        Metric(tr("性能记录", "Results"), String(data.records.count))
                        Metric(tr("跨芯片对照", "Across chips"), String(data.comparisons.count))
                        Metric(tr("本地趋势", "Local trends"), String(data.trends.count))
                    }.padding(.vertical, 8)
                    if segment == 4 { AdvicePanel(data: data) }
                    else if segment == 0 { records(data) }
                    else if segment == 1 { comparisons(data) }
                    else { trends(data) }
                    Text(data.caveat).foregroundStyle(.secondary).font(.caption)
                } else {
                    Text(app.insightsError ?? tr("正在读取本地数据…", "Reading local data…"))
                }
            }.padding(22)
        }
        .disabled(app.busy && segment != 3)
        .onAppear { app.perform { await app.fetchInsights() } }
    }

    private func records(_ data: Insights) -> some View {
        let filtered = data.records.filter { item in
            let names = [item.chip, item.model, item.backend, item.quantization]
            let family = item.chip.components(separatedBy: " ")
            return (filter.isEmpty || family.contains(filter))
                && (search.isEmpty || names.joined(separator: " ").localizedCaseInsensitiveContains(search))
        }
        return Panel("Apple Silicon", icon: "cpu") {
            HStack {
                Picker(tr("系列", "Family"), selection: $filter) {
                    Text(tr("全部", "All")).tag("")
                    ForEach(data.families, id: \.self) { name in Text(name).tag(name) }
                }.fixedSize()
                TextField(tr("搜索型号、模型、入口或量化", "Search chips, models, backends or quantization"), text: $search).textFieldStyle(.roundedBorder)
            }
            if filtered.isEmpty {
                Text(tr("此筛选条件下暂无实测。可在实验室运行推理性能，或导入自愿分享的成绩。", "No results for this filter. Run an inference benchmark or import shared measurements."))
            }
            LazyVStack(spacing: 10) {
                ForEach(filtered) { item in
                    Divider()
                    HStack {
                        VStack(alignment: .leading, spacing: 5) {
                            Text(item.model).font(.headline).lineLimit(1).truncationMode(.middle)
                            Text([item.chip, item.memoryGib > 0 ? "\(item.memoryGib) GiB" : "—", labBackend(item.backend), item.quantization]
                                .joined(separator: " · ")).foregroundStyle(.secondary)
                            Text(provenance(item.source) + "　" + (item.comparable ? item.cohort : tr("缺乏可比证据", "Insufficient evidence")))
                                .font(.caption).foregroundStyle(.secondary)
                        }
                        Spacer()
                        VStack(alignment: .trailing) {
                            Text(rate(item.generationTps)).bold()
                            Text(tr("首段 ", "TTFT ") + seconds(item.ttftS))
                        }.monospacedDigit()
                        if let run = item.run, item.source == "local" {
                            Button(tr("查看报告", "View report")) { app.page = .lab; app.showLabReport(run) }
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder private func comparisons(_ data: Insights) -> some View {
        if data.comparisons.isEmpty {
            Text(tr("需要同一来源、同一任务和不同芯片的可比实测。", "A comparison needs the same source and workload across different chips."))
        }
        ForEach(data.comparisons) { series in
            Panel(series.model, icon: "chart.bar") {
                Text([provenance(series.source), labBackend(series.backend), series.quantization, series.cohort]
                     .joined(separator: " · ")).foregroundStyle(.secondary)
                ForEach(series.points.indices, id: \.self) { i in
                    let point = series.points[i]
                    HStack {
                        Text(point.chip + " · \(point.memoryGib) GiB")
                        Spacer()
                        Text(rate(point.generationTps))
                        Text(tr("首段 ", "TTFT ") + seconds(point.ttftS))
                        Text("n = \(point.count)").foregroundStyle(.secondary)
                    }.monospacedDigit()
                    ProgressView(value: point.generationTps, total: max(0.001, series.points.map(\.generationTps).max() ?? 0))
                }
                Text(tr("各芯片展示组内中位数。", "Median per chip in this group.")).font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    @ViewBuilder private func trends(_ data: Insights) -> some View {
        if data.trends.isEmpty {
            Text(tr("用同一模型、同一设置在本机完成至少两轮推理性能评测后，这里将显示变化。", "Run inference at least twice with the same model and settings on this Mac to see changes over time."))
        }
        ForEach(data.trends) { item in
            Panel(item.model, icon: "chart.xyaxis.line") {
                TrendView(trend: item)
                DisclosureGroup(tr("查看各次实测", "Show measurements")) {
                    ForEach(item.points.reversed()) { point in
                        HStack {
                            Text(labDate(point.created))
                            Spacer()
                            Text(rate(point.generationTps))
                            Text(seconds(point.ttftS))
                            Button(tr("查看报告", "View report")) { app.page = .lab; app.showLabReport(point.run) }
                        }
                    }
                }
            }
        }
    }
}

struct TrendView: View {
    let trend: Insights.Trend
    var body: some View {
        HStack {
            Text([trend.chip, labBackend(trend.backend), trend.quantization].joined(separator: " · "))
            Spacer()
            if let change = trend.changePct {
                Text(String(format: "%+.1f%%", change)).monospacedDigit().bold()
            }
        }
        Chart {
            ForEach(trend.points.indices, id: \.self) { index in
                let point = trend.points[index]
                LineMark(x: .value("Run", index + 1), y: .value("token/s", point.generationTps))
                PointMark(x: .value("Run", index + 1), y: .value("token/s", point.generationTps))
            }
        }
        .chartXAxis(.hidden).chartYAxisLabel("token/s").foregroundStyle(.teal).frame(height: 145)
        if let first = trend.points.first, let last = trend.points.last {
            HStack {
                Text(labDate(first.created) + "　" + rate(first.generationTps))
                Spacer()
                Text(labDate(last.created) + "　" + rate(last.generationTps))
            }.font(.caption).foregroundStyle(.secondary)
        }
    }
}
