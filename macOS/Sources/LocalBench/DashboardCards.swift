import BenchCore
import SwiftUI

private let ocean = Color(red: 0.04, green: 0.13, blue: 0.20)
private let mintInk = Color(red: 0.39, green: 0.96, blue: 0.84)

@MainActor
struct DashboardHero: View {
    @EnvironmentObject private var app: Workspace

    private var memoryLine: String {
        guard let bytes = app.device?.physical else { return app.cliLabel }
        return String(format: "%.0f GiB", bytes / 1073741824) + " · " +
            quickText("统一内存", "Unified memory", "ユニファイドメモリ", "통합 메모리")
    }

    var body: some View {
        HStack(spacing: 14) {
            ZStack(alignment: .leading) {
                LinearGradient(colors: [ocean, Color(red: 0.05, green: 0.25, blue: 0.32),
                                        Color(red: 0.12, green: 0.16, blue: 0.35)],
                               startPoint: .topLeading, endPoint: .bottomTrailing)
                GeometryReader { proxy in
                    ChipIllustration()
                        .frame(width: proxy.size.width * 0.52, height: proxy.size.height)
                        .offset(x: proxy.size.width * 0.495)
                }
                HStack {
                    VStack(alignment: .leading, spacing: 0) {
                        Label("LOCALBENCH   /   " + "v" + app.appVersion, systemImage: "cpu")
                            .font(.system(size: 11, weight: .semibold, design: .monospaced)).foregroundStyle(mintInk)
                        Spacer()
                        Text(app.device?.chip ?? "Mac")
                            .font(.system(size: 32, weight: .bold, design: .rounded))
                            .lineLimit(2).minimumScaleFactor(0.68)
                            .accessibilityAddTraits(.isHeader)
                        Text(memoryLine).font(.headline).padding(.top, 6).lineLimit(1).minimumScaleFactor(0.82)
                        if let os = app.device?.os {
                            Text(os).font(.caption).lineLimit(1).padding(.top, 4).foregroundStyle(.white.opacity(0.75))
                        }
                        Spacer()
                        Button { app.runQuickHardware() } label: {
                            Label(quickText("一键硬件测试", "Quick hardware test", "ハードウェアを診断", "빠른 하드웨어 진단"),
                                  systemImage: "play.fill")
                                .font(.headline).foregroundStyle(ocean).padding(.horizontal, 18).padding(.vertical, 11)
                                .background(mintInk, in: Capsule())
                        }
                        .buttonStyle(.plain).disabled(app.busy)
                        .accessibilityHint(quickText("无需模型，在本机运行硬件测试", "Run locally without a model",
                                                     "モデルなしでローカル診断", "모델 없이 로컬에서 진단"))
                        Text(quickText("免费 · 无需模型 · 约 5 秒", "Free · no model · about 5 s",
                                       "無料 · モデル不要 · 約 5 秒", "무료 · 모델 불필요 · 약 5초"))
                            .foregroundStyle(.white.opacity(0.82)).font(.caption).padding(.top, 8)
                    }.padding(22)
                    Spacer(minLength: 0)
                }.frame(maxWidth: 330, alignment: .leading)
            }
            .foregroundStyle(.white)
            .clipShape(RoundedRectangle(cornerRadius: 19, style: .continuous))
            ScoreTile()
                .frame(minWidth: 215, idealWidth: 245, maxWidth: 275)
                .layoutPriority(1)
        }.frame(height: 252)
    }
}

struct ScoreRing: View {
    let score: Double?
    var compact = false

    var body: some View {
        ZStack {
            Circle()
                .stroke(.secondary.opacity(0.12), lineWidth: compact ? 5 : 10)
            if let score {
                Circle().trim(from: 0, to: max(0, min(1, score / 100)))
                    .stroke(AngularGradient(colors: [.teal, .blue, .indigo, .teal], center: .center),
                            style: StrokeStyle(lineWidth: compact ? 5 : 10, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                VStack(spacing: 1) {
                    Text(String(format: "%.1f", score))
                        .font(.system(size: compact ? 20 : 32, weight: .bold, design: .rounded)).monospacedDigit()
                    Text("/ 100").font(.caption2.weight(.medium)).foregroundStyle(.secondary)
                }
            } else {
                Circle().stroke(.teal.opacity(0.42), style: StrokeStyle(lineWidth: 8, dash: [2, 6]))
                Image(systemName: "gauge.with.dots.needle.50percent")
                    .font(.system(size: 39, weight: .light)).foregroundStyle(.teal)
            }
        }.padding(5).aspectRatio(1, contentMode: .fit)
        .accessibilityElement(children: .combine)
    }
}

@MainActor
private struct ScoreTile: View {
    @EnvironmentObject private var app: Workspace
    private var latest: CheckupReport? { app.dashboardLatest }
    private var score: DashboardScore? { latest.flatMap { DashboardScore($0) } }

    var body: some View {
        VStack(spacing: 9) {
            HStack {
                Label(quickText("最近体检", "Last checkup", "最新の診断", "최근 진단"), systemImage: "gauge.medium")
                    .font(.headline)
                Spacer()
                if let item = latest {
                    Text(checkLabel(item.mode ?? "standard"))
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            Spacer(minLength: 0)
            ScoreRing(score: score?.value).frame(width: 117, height: 117)
            Text(scoreTitle).font(.callout.weight(.medium)).lineLimit(2).multilineTextAlignment(.center)
            if let item = latest {
                Button(tr("查看报告", "View report")) { app.openCheckup(item.run) }.buttonStyle(.link)
            } else {
                Text(quickText("运行一次测试，查看各项得分", "Run a test to see individual scores.",
                               "テスト後に項目別得点を表示", "테스트 후 항목별 점수를 확인하세요."))
                    .font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.center)
            }
            Spacer(minLength: 0)
        }.padding(17).frame(maxWidth: .infinity)
            .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 19))
            .overlay(RoundedRectangle(cornerRadius: 19).stroke(.primary.opacity(0.07)))
    }

    private var scoreTitle: String {
        if let score { return score.title }
        return latest == nil ? tr("尚未测试", "Untested") : tr("缺少证据", "Insufficient evidence")
    }
}

@MainActor
struct ActivityTile: View {
    @EnvironmentObject private var app: Workspace

    var body: some View {
        Panel(quickText("近期变化", "Recent activity", "最近の変化", "최근 활동"), icon: "clock.arrow.circlepath") {
            if let latest = app.dashboardLatest, let alert = latest.regressions.first {
                Label(checkLabel(alert.metric) + String(format: "   %.2f → %.2f  (%+.1f%@)",
                    alert.before, alert.after, alert.change, alert.unit), systemImage: "exclamationmark.triangle")
                    .foregroundStyle(.orange).monospacedDigit()
            } else if let trend = app.insights?.trends.first, let delta = trend.changePct {
                HStack {
                    Text(trend.model).lineLimit(1).truncationMode(.middle)
                    Spacer()
                    Text(String(format: "%+.1f%%", delta)).foregroundStyle(.secondary)
                    Text("token/s").font(.caption.monospaced())
                }
            }
            ForEach(app.dashboardRecords.prefix(3)) { item in
                Button { app.openCheckup(item.run) } label: {
                    HStack(spacing: 10) {
                        Image(systemName: "cpu").foregroundStyle(.teal)
                        Text(item.model ?? item.chip).font(.callout.bold()).lineLimit(1).truncationMode(.middle)
                        Text(checkLabel(item.mode ?? "standard")).font(.caption).foregroundStyle(.secondary)
                        Spacer(minLength: 2)
                        Text(label(item.status)).font(.caption)
                        Text(labDate(item.created)).font(.caption).foregroundStyle(.secondary)
                        Image(systemName: "chevron.right").font(.caption2).foregroundStyle(.secondary)
                    }.contentShape(Rectangle())
                }.buttonStyle(.plain)
            }
            ForEach(app.labHistory.filter { $0.archived != true }.prefix(2)) { item in
                Button {
                    app.page = .lab
                    app.showLabReport(item.run)
                } label: {
                    HStack(spacing: 10) {
                        Image(systemName: "testtube.2").foregroundStyle(.teal)
                        Text(item.models.joined(separator: " · ")).font(.callout.bold()).lineLimit(1).truncationMode(.middle)
                        Spacer(minLength: 2)
                        if item.synthetic { Text(tr("合成回放", "Synthetic replay")).font(.caption).foregroundStyle(.orange) }
                        Text(label(item.status)).font(.caption)
                        Text(labDate(item.created)).font(.caption).foregroundStyle(.secondary)
                        Image(systemName: "chevron.right").font(.caption2).foregroundStyle(.secondary)
                    }.contentShape(Rectangle())
                }.buttonStyle(.plain)
            }
            if app.dashboardRecords.isEmpty && app.labHistory.allSatisfy({ $0.archived == true }) {
                Text(quickText("体检和实验室记录会显示在这里。", "Checkups and Lab runs appear here.",
                               "診断とラボの記録をここに表示します。", "진단 및 랩 기록이 여기에 표시됩니다."))
                    .foregroundStyle(.secondary)
            }
        }
    }
}

@MainActor
struct DashboardPreferences: View {
    @EnvironmentObject var app: Workspace
    @AppStorage("expertMode") private var expert = false
    @AppStorage("appearance") private var appearance = "system"
    @AppStorage("liveMonitor") private var live = true
    @AppStorage("floatOnLaunch") private var float = false
    @AppStorage("focusDuringRuns") private var focus = false

    var body: some View {
        Panel(quickText("工作台与外观", "Dashboard & appearance", "ダッシュボードと外観", "대시보드 및 모양"),
              icon: "rectangle.3.group") {
            Picker(quickText("外观", "Appearance", "外観", "모양"), selection: $appearance) {
                Text(quickText("跟随系统", "System", "システム", "시스템")).tag("system")
                Text(quickText("浅色", "Light", "ライト", "라이트")).tag("light")
                Text(quickText("深色", "Dark", "ダーク", "다크")).tag("dark")
            }.pickerStyle(.segmented).frame(maxWidth: 470)
            Toggle(quickText("专家模式", "Expert mode", "エキスパートモード", "전문가 모드"), isOn: $expert)
            Toggle(quickText("显示实时 CPU、GPU 和内存", "Monitor CPU, GPU and memory",
                             "CPU、GPU、メモリを監視", "CPU, GPU, 메모리 모니터링"), isOn: $live)
            Toggle(quickText("运行期间自动切换到专注视图", "Open focus view during runs",
                             "実行時に集中表示を開く", "실행 시 집중 화면 열기"), isOn: $focus)
            Toggle(quickText("启动时显示桌面悬浮窗", "Show the floating monitor on launch",
                             "起動時にモニターを表示", "시작 시 플로팅 모니터 표시"), isOn: $float)
            MonitorButton()
            Text(quickText("仅在显示时每两秒读取本机计数器。监测数据保留在内存中，缺少读数时显示 —。",
                           "While visible, the monitor reads local counters every two seconds. Samples stay in memory. Missing values display as —.",
                           "表示中のみ 2 秒ごとに取得し、メモリ内で処理します。未取得は — です。",
                           "표시 중 2초마다 로컬 데이터를 읽고 메모리에만 보관합니다. 측정 불가 항목은 — 로 표시합니다."))
                .font(.caption).foregroundStyle(.secondary)
        }
    }
}

@MainActor
struct MonitorButton: View {
    @EnvironmentObject var app: Workspace
    var body: some View {
        Button { app.toggleMonitor() } label: {
            Label(app.floating ? quickText("隐藏悬浮窗", "Hide monitor", "モニターを隠す", "모니터 숨기기") :
                      quickText("桌面悬浮窗", "Floating monitor", "フローティング表示", "플로팅 모니터"),
                  systemImage: "macwindow.on.rectangle")
        }
    }
}
