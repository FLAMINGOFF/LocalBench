import AppKit
import BenchCore
import SwiftUI

@MainActor
struct ProgressToolbar: View {
    @EnvironmentObject private var app: Workspace

    var body: some View {
        HStack {
            Text(app.currentTask).font(.callout).lineLimit(1)
            Spacer()
            MonitorButton()
            Button { app.focusRun = true } label: {
                Label(quickText("专注视图", "Focus view", "集中表示", "집중 화면"), systemImage: "viewfinder")
            }.keyboardShortcut("f", modifiers: [.option, .command])
        }.padding(.horizontal, 18).padding(.vertical, 10)
            .background(.bar)
    }
}

@MainActor
struct FocusProgress: View {
    @EnvironmentObject private var app: Workspace
    @AppStorage("liveMonitor") private var live = true
    @State private var confirmStop = false

    private var isLab: Bool { app.page == .lab }
    private var isHardware: Bool { app.page == .hardware }
    private var headline: String {
        if isHardware { return tr("AI 体检", "AI checkup") }
        return isLab ? tr("评测实验室", "Benchmark Lab") : tr("经典测试", "Classic test")
    }

    private var synthetic: Bool {
        if isHardware { return false }
        return isLab ? (!app.labLive.resuming && app.labDraft.backend == .demo) : app.live.synthetic
    }

    var body: some View {
        ZStack {
            LinearGradient(colors: [Color(red: 0.03, green: 0.10, blue: 0.16),
                                    Color(red: 0.02, green: 0.19, blue: 0.24),
                                    Color(red: 0.09, green: 0.13, blue: 0.24)],
                           startPoint: .topLeading, endPoint: .bottomTrailing)
                .ignoresSafeArea()
            VStack(spacing: 18) {
                HStack {
                    Label("LocalBench", systemImage: "waveform.path.ecg").font(.title3.bold())
                    Text(" / " + headline).foregroundStyle(.secondary)
                    Spacer()
                    MonitorButton()
                    Button { app.toggleProgressScreen() } label: {
                        Label(quickText("切换全屏", "Toggle full screen", "フルスクリーンを切り替え", "전체 화면 전환"),
                              systemImage: "arrow.up.left.and.arrow.down.right")
                    }
                    Button { app.closeProgressView() } label: {
                        Label(quickText("返回详情", "Show details", "詳細に戻る", "세부 정보 보기"),
                              systemImage: "arrow.down.right.and.arrow.up.left")
                    }.keyboardShortcut(.cancelAction)
                }
                Spacer(minLength: 4)
                HStack(spacing: 40) {
                    ChipIllustration().frame(width: 275, height: 226)
                    VStack(alignment: .leading, spacing: 12) {
                        if synthetic {
                            Label(tr("合成回放，不代表本机性能。", "Synthetic replay. Results do not reflect this Mac."),
                                  systemImage: "info.circle").foregroundStyle(.orange)
                        }
                        Text(isLab ? app.labLive.model : (app.device?.chip ?? "LocalBench"))
                            .font(.headline).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
                        Text(app.currentTask).font(.system(size: 36, weight: .bold, design: .rounded))
                            .lineLimit(2).minimumScaleFactor(0.62).accessibilityAddTraits(.isHeader)
                        progress
                        TimelineView(.periodic(from: .now, by: 1)) { time in
                            Text(tr("已用时间", "Elapsed") + "  " + duration(time.date.timeIntervalSince(app.runStarted)))
                                .font(.callout).foregroundStyle(.secondary).monospacedDigit()
                        }
                        if isLab && app.labLive.phase == "paused" {
                            Label(tr("已暂停", "Paused"), systemImage: "pause.fill").foregroundStyle(.orange)
                        }
                    }.frame(maxWidth: 400, alignment: .leading)
                }
                Spacer(minLength: 4)
                if live { DeviceMeters(monitor: app.dashboardMonitor).frame(maxWidth: 760) }
                HStack(spacing: 18) {
                    if isLab { LabQueueControls() }
                    if !isLab && !isHardware {
                        Button(tr("暂停", "Pause")) { app.signal(stop: false) }
                    }
                    Button(tr("停止评测", "Stop test"), role: .destructive) { confirmStop = true }
                        .disabled(isLab && app.labLive.stopping)
                }.controlSize(.large).padding(.top, 6)
            }.padding(34)
        }
        .environment(\.colorScheme, .dark)
        .tint(.mint)
        .alert(tr("停止评测", "Stop test"), isPresented: $confirmStop) {
            Button(tr("取消", "Cancel"), role: .cancel) {}
            Button(tr("停止", "Stop"), role: .destructive) {
                if isLab { app.stopLab() } else { app.signal(stop: true) }
            }
        }
    }

    @ViewBuilder private var progress: some View {
        if let (done, total) = app.runProgress {
            ProgressView(value: Double(done), total: Double(total))
            Text("\(done) / \(total)").monospacedDigit()
        } else if isHardware && app.quickHardware {
            let phases = ["copy", "cpu", "gpu", "attention"]
            if let current = phases.firstIndex(of: app.checkupEvent?.phase ?? "") {
                HStack(spacing: 8) {
                    ForEach(phases.indices, id: \.self) { index in
                        Capsule().fill(index <= current ? Color.mint : Color.white.opacity(0.18)).frame(height: 5)
                    }
                }
                Text("\(current + 1) / \(phases.count)").monospacedDigit()
            } else {
                ProgressView().progressViewStyle(.linear)
            }
        } else {
            ProgressView().progressViewStyle(.linear)
        }
    }
}
