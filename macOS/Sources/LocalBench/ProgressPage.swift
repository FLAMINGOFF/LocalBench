import BenchCore
import SwiftUI

@MainActor
struct ProgressPage: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        let live = app.live
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                Text(app.running ? tr("运行中", "Running") : tr("最近一次运行", "Last run")).font(.largeTitle.bold())
                Text(live.run).font(.callout.monospaced()).textSelection(.enabled)
                if live.synthetic {
                    Label(tr("合成回放 · 虚拟时钟", "Synthetic replay · Virtual clock"), systemImage: "info.circle.fill")
                        .foregroundStyle(.orange)
                }
                Panel(tr("执行状态", "Run status"), icon: "waveform.path.ecg") {
                    HStack(alignment: .top) {
                        Metric(tr("阶段", "Phase"), label(live.phase), live.question)
                        Metric(tr("配置", "Setup"), live.side.isEmpty ? tr("待派发", "Queued") : live.side,
                               live.context.map { "\($0 / 1024)K" })
                        Metric(tr("已完成固定请求", "Fixed requests completed"), "\(live.completed) / \(live.total.map { String($0) } ?? "—")")
                        Metric(tr("输入 token", "Prompt tokens"), live.inputTokens.map { String($0) } ?? tr("未知", "Unknown"))
                    }
                    if let total = live.total, total > 0 {
                        ProgressView(value: min(Double(live.completed), Double(total)), total: Double(total))
                    } else if app.running {
                        ProgressView().progressViewStyle(.linear)
                    }
                    if let updated = live.lastUpdate {
                        Text(tr("最近事件　\(label(live.lastEvent))　·　\(updated.formatted(date: .omitted, time: .standard))", "Last event \(label(live.lastEvent)) · \(updated.formatted(date: .omitted, time: .standard))"))
                            .foregroundStyle(.secondary)
                    }
                    if !live.reason.isEmpty && live.reason != "ok" { Text(live.reason) }
                }
                Panel(tr("系统资源与时间", "Resources & time"), icon: "memorychip") {
                    TimelineView(.periodic(from: .now, by: 1)) { frame in
                        let now = frame.date
                        if app.running, let cutoff = live.soakEnd, now >= cutoff {
                            Label(tr("等待最后一题", "Waiting for last item"), systemImage: "hourglass")
                        }
                        HStack(alignment: .top) {
                            Metric(tr("可用内存", "Available"), memory(live.available))
                            Metric(tr("内存压力", "Memory pressure"), label(live.pressure))
                            if app.running, let eta = live.eta {
                                Metric(tr("预计剩余", "Estimated remaining"), duration(eta.timeIntervalSince(now)), eta.formatted())
                            } else {
                                Metric(tr("预计剩余", "Estimated remaining"), app.running ? tr("待校准", "Needs calibration") : "—")
                            }
                            if app.running, let end = live.end {
                                if now >= end {
                                    let cutoff = live.grace ?? end.addingTimeInterval(60)
                                    Metric(tr("夜间宽限上限", "Max. grace period"), duration(cutoff.timeIntervalSince(now)))
                                } else {
                                    Metric(tr("夜间截止", "Overnight deadline"), end.formatted())
                                }
                            }
                        }
                    }
                }
                if app.running {
                    SleepToggle()
                    HStack {
                        Button(tr("暂停并保存", "Pause and save")) { app.signal(stop: false) }
                        Button(tr("停止测试", "Stop test"), role: .destructive) { app.signal(stop: true) }
                    }.controlSize(.large)
                    Text(tr("已派发题不会自动重抽。中断的短测或持续验证会重开整轮。", "Dispatched items are never redrawn automatically. Interrupted short and endurance tests restart from the beginning of the round."))
                        .foregroundStyle(.secondary)
                }
            }.padding(24)
        }
    }
}
