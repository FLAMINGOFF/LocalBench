import BenchCore
import SwiftUI

@MainActor
struct ProgressPage: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        let live = app.live
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                Text(app.running ? "运行中" : "最近一次运行").font(.largeTitle.bold())
                Text(live.run).font(.callout.monospaced()).textSelection(.enabled)
                if live.synthetic {
                    Label("合成回放 · 虚拟时钟", systemImage: "info.circle.fill")
                        .foregroundStyle(.orange)
                }
                Panel("执行状态", icon: "waveform.path.ecg") {
                    HStack(alignment: .top) {
                        Metric("阶段", label(live.phase), live.question)
                        Metric("配置", live.side.isEmpty ? "待派发" : live.side,
                               live.context.map { "\($0 / 1024)K" })
                        Metric("已完成固定请求", "\(live.completed) / \(live.total.map { String($0) } ?? "—")")
                        Metric("输入 token", live.inputTokens.map { String($0) } ?? "未知")
                    }
                    if let total = live.total, total > 0 {
                        ProgressView(value: min(Double(live.completed), Double(total)), total: Double(total))
                    } else if app.running {
                        ProgressView().progressViewStyle(.linear)
                    }
                    if let updated = live.lastUpdate {
                        Text("最近事件　\(label(live.lastEvent))　·　\(updated.formatted(date: .omitted, time: .standard))")
                            .foregroundStyle(.secondary)
                    }
                    if !live.reason.isEmpty && live.reason != "ok" { Text(live.reason) }
                }
                Panel("系统资源与时间", icon: "memorychip") {
                    TimelineView(.periodic(from: .now, by: 1)) { frame in
                        let now = frame.date
                        if app.running, let cutoff = live.soakEnd, now >= cutoff {
                            Label("等待最后一题", systemImage: "hourglass")
                        }
                        HStack(alignment: .top) {
                            Metric("可用内存", memory(live.available))
                            Metric("内存压力", label(live.pressure))
                            if app.running, let eta = live.eta {
                                Metric("预计剩余", duration(eta.timeIntervalSince(now)), eta.formatted())
                            } else {
                                Metric("预计剩余", app.running ? "待校准" : "—")
                            }
                            if app.running, let end = live.end {
                                if now >= end {
                                    let cutoff = live.grace ?? end.addingTimeInterval(60)
                                    Metric("夜间宽限上限", duration(cutoff.timeIntervalSince(now)))
                                } else {
                                    Metric("夜间截止", end.formatted())
                                }
                            }
                        }
                    }
                }
                if app.running {
                    HStack {
                        Button("暂停并保存") { app.signal(stop: false) }
                        Button("停止测试", role: .destructive) { app.signal(stop: true) }
                    }.controlSize(.large)
                    Text("已派发题不会自动重抽。中断的短测或持续验证会重开整轮。")
                        .foregroundStyle(.secondary)
                }
            }.padding(24)
        }
    }
}
