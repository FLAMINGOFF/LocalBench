import AppKit
import BenchCore
import SwiftUI

@main
@MainActor
struct LocalBenchApp: App {
    @NSApplicationDelegateAdaptor(Workspace.self) private var workspace

    @AppStorage("appLanguage") private var language = "zh"
    @AppStorage("appearance") private var appearance = "system"
    @AppStorage("menuExtra") private var menuExtra = true

    var body: some Scene {
        Window("LocalBench", id: "main") {
            Dashboard()
                .environmentObject(workspace)
                .environment(\.locale, Locale(identifier: language))
                .id(language)
                .preferredColorScheme(dashboardScheme(appearance))
                .onAppear { ReleaseUpdater.configure() }
                .onOpenURL { url in workspace.verifyCertificateLink(url) }
                .frame(minWidth: 1000, minHeight: 670)
                .tint(.teal)
        }
        .defaultSize(width: 1160, height: 820)
        .windowResizability(.contentMinSize)
        .commands { BenchCommands(app: workspace) }

        MenuBarExtra(isInserted: $menuExtra) {
            VStack {
                StatusPanel().environmentObject(workspace)
                MonitorButton().environmentObject(workspace).padding(.bottom, 12)
            }.preferredColorScheme(dashboardScheme(appearance))
        } label: {
            MenuIndicator(app: workspace)
        }.menuBarExtraStyle(.window)
    }
}

@MainActor
struct Dashboard: View {
    @EnvironmentObject var app: Workspace

    @AppStorage("expertMode") private var expert = false

    private func route(_ page: Page, _ title: String, _ symbol: String) -> some View {
        Button { app.page = page } label: {
            Label(title, systemImage: symbol).font(.headline)
        }
        .buttonStyle(.plain).disabled(app.busy)
        .listRowBackground(app.page == page ? Color.teal.opacity(0.15) : Color.clear)
    }

    var body: some View {
        NavigationSplitView {
            VStack(spacing: 0) {
                List {
                    Button { app.showPalette = true } label: {
                        HStack {
                            Label(paletteTitle, systemImage: "magnifyingglass")
                            Spacer()
                            Text("⌘K").foregroundStyle(.secondary)
                        }
                    }.buttonStyle(.plain).disabled(app.busy)
                    route(.home, tr("首页", "Home"), "house")
                    route(.hardware, tr("AI 体检与芯片", "Checkup & chips"), "cpu")
                    Button {
                        app.page = .lab
                        if app.labTab != .community { app.refreshLabHistory() }
                    } label: {
                        Label(tr("评测实验室", "Benchmark Lab"), systemImage: "testtube.2")
                            .font(.headline).foregroundStyle(.teal)
                    }
                    .buttonStyle(.plain)
                    .disabled(app.busy)
                    .listRowBackground(app.page == .lab ? Color.teal.opacity(0.15) : Color.clear)
                    Button {
                        app.page = .plan
                    } label: {
                        Label(tr("测试计划", "Test plan"), systemImage: "slider.horizontal.3").font(.headline)
                    }
                    .buttonStyle(.plain)
                    .disabled(app.busy)
                    .listRowBackground(app.page == .plan ? Color.teal.opacity(0.15) : Color.clear)
                    if !app.live.run.isEmpty || (app.running && app.page == .progress) {
                        Button {
                            app.page = .progress
                        } label: {
                            Label(tr("运行进度", "Progress"), systemImage: "waveform.path.ecg")
                        }.buttonStyle(.plain).disabled(app.busy && app.page != .progress)
                    }
                    route(.toolbox, tr("工具箱", "Toolbox"), "wrench.and.screwdriver")
                    route(.preferences, tr("设置与诊断", "Settings & diagnostics"), "gearshape")
                    if expert || !app.history.isEmpty || app.page == .plan || app.page == .progress {
                        Section(tr("经典测试记录", "Classic runs")) {
                            if app.history.isEmpty {
                                Text(tr("暂无记录", "No runs yet")).foregroundStyle(.secondary)
                            }
                            ForEach(app.history) { item in
                                Button {
                                    app.openReport(item.run)
                                } label: {
                                    VStack(alignment: .leading, spacing: 5) {
                                        HStack {
                                            Text(Preset(rawValue: item.preset)?.title ?? item.preset)
                                            Spacer()
                                            Text(label(item.status)).font(.caption)
                                        }
                                        Text((item.synthetic == true ? tr("合成 · ", "Synthetic · ") : "") + item.created)
                                            .font(.caption).foregroundStyle(.secondary)
                                    }
                                    .padding(.vertical, 5).contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)
                                .disabled(app.busy)
                                .help(item.reason ?? item.run)
                                .listRowBackground(app.page == .report(item.run)
                                                   ? Color.teal.opacity(0.15) : Color.clear)
                            }
                        }
                    }
                }
                .listStyle(.sidebar)
                Divider()
                HStack {
                    Menu {
                        Picker(tr("语言", "Language"), selection: $app.language) {
                            Text("简体中文").tag("zh")
                            Text("English").tag("en")
                            Text("日本語").tag("ja")
                            Text("한국어").tag("ko")
                        }
                    } label: {
                        Label(tr("语言", "Language"), systemImage: "globe").labelStyle(.iconOnly)
                    }.fixedSize()
                    Menu {
                        Button(tr("选择命令行程序…", "Choose CLI…")) { app.chooseExecutable() }
                        if app.selection.source == .selected {
                            Button(tr("恢复默认命令行", "Restore default CLI")) { app.restoreDefaultCLI() }
                        }
                    } label: {
                        Label(app.cliLabel, systemImage: "terminal")
                    }.help(app.executable).lineLimit(1)
                    Spacer()
                    Button { app.refresh() } label: {
                        Label(tr("刷新", "Refresh"), systemImage: "arrow.clockwise").labelStyle(.iconOnly)
                    }.keyboardShortcut("r")
                }
                .buttonStyle(.borderless).padding().disabled(app.busy)
            }
            .navigationSplitViewColumnWidth(min: 210, ideal: 240, max: 300)
        } detail: {
            VStack(spacing: 0) {
                if let deadline = app.sleepDeadline { SleepCountdown(deadline: deadline) }
                if let notice = app.notice {
                    HStack {
                        Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                        Text(notice).textSelection(.enabled).lineLimit(6)
                        Spacer()
                        Button { app.notice = nil } label: {
                            Label(tr("关闭提示", "Dismiss"), systemImage: "xmark").labelStyle(.iconOnly)
                        }.buttonStyle(.plain)
                    }.padding().background(.orange.opacity(0.1))
                }
                if app.busy && !app.running { ProgressView().progressViewStyle(.linear) }
                if app.running && !app.focusRun { ProgressToolbar() }
                switch app.page {
                case .home: HomePage()
                case .hardware: HardwarePage()
                case .preferences: PreferencesPage()
                case .toolbox: Toolbox()
                case .lab: LabPage()
                case .plan: Planner()
                case .progress: ProgressPage()
                case .report:
                    if let report = app.report { ReportPage(report: report).id(report.run) }
                }
            }
            .background(Color(nsColor: .windowBackgroundColor))
        }
        .overlay {
            if app.running && app.focusRun { FocusProgress() }
        }
        .sheet(isPresented: $app.showCertificate) { CertificateSheet().environmentObject(app) }
        .sheet(isPresented: $app.showPalette) { CommandPalette().environmentObject(app) }
    }
}

struct Panel<Content: View>: View {
    let title: String
    let icon: String
    let content: Content

    init(_ title: String, icon: String, @ViewBuilder content: () -> Content) {
        self.title = title
        self.icon = icon
        self.content = content()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Image(systemName: icon).foregroundStyle(.teal)
                Text(title).font(.headline).accessibilityAddTraits(.isHeader)
            }
            content
        }
        .padding(18).frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 13))
        .overlay(RoundedRectangle(cornerRadius: 13).stroke(.primary.opacity(0.08)))
    }
}

@MainActor
struct Metric: View {
    let title: String
    let value: String
    var footnote: String?

    init(_ title: String, _ value: String, _ footnote: String? = nil) {
        self.title = title
        self.value = value
        self.footnote = footnote
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.callout).foregroundStyle(.secondary)
            Text(value).font(.system(.title3, design: .rounded).weight(.semibold))
                .monospacedDigit().minimumScaleFactor(0.75)
            if let footnote { Text(footnote).font(.caption).foregroundStyle(.secondary) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}

func label(_ key: String) -> String {
    switch key {
    case "ok": return tr("可尝试", "Ready")
    case "high": return tr("高风险", "High risk")
    case "near": return tr("接近上限", "Near limit")
    case "blocked": return tr("阻止", "Blocked")
    case "pass": return tr("通过", "Pass")
    case "fail": return tr("未通过", "Fail")
    case "unverified": return tr("未验证", "Unverified")
    case "untested": return tr("未测", "Untested")
    case "na": return tr("不适用", "N/A")
    case "complete": return tr("已完成", "Complete")
    case "completed": return tr("已完成", "Complete")
    case "incomplete": return tr("未完成", "Incomplete")
    case "paused": return tr("暂停", "Paused")
    case "stopped": return tr("已停止", "Stopped")
    case "interrupted": return tr("已中断", "Interrupted")
    case "running": return tr("运行中", "Running")
    case "error": return tr("错误", "Error")
    case "partial": return tr("部分完成", "Partial")
    case "scheduled": return tr("待执行", "Scheduled")
    case "expired": return tr("已过期", "Expired")
    case "failed": return tr("故障", "Failed")
    case "cancelled": return tr("已取消", "Cancelled")
    case "first": return tr("首跑", "First run")
    case "warmup": return tr("预热", "Warmup")
    case "short": return tr("短测", "Short test")
    case "zh": return tr("中文", "Chinese")
    case "python": return "Python"
    case "document": return tr("同文档测速", "Same-document speed")
    case "retrieval": return tr("长文检索", "Long context")
    case "soak": return tr("持续测试", "Endurance")
    case "done": return tr("完成", "Done")
    case "skipped": return tr("跳过", "Skipped")
    case "dispatch": return tr("派题", "Dispatch")
    case "result": return tr("判定完成", "Graded")
    case "verified": return tr("已验证", "Verified")
    case "prefill": return tr("读入", "Prefill")
    case "session_start": return tr("启动", "Starting")
    case "session_end": return tr("运行结束", "Run ended")
    case "first_text": return tr("收到正文", "First text")
    case "soak_start": return tr("持续测试开始", "Endurance started")
    case "soak_end": return tr("持续测试结束", "Endurance ended")
    case "locked": return tr("已锁定", "Locked")
    case "normal": return tr("正常", "Normal")
    case "warning": return tr("预警", "Warning")
    case "critical": return tr("紧急", "Critical")
    case "pending": return tr("待判", "Pending")
    case "tail": return tr("等待最后一题", "Waiting for last item")
    case "soak_tail": return tr("等待最后一题", "Waiting for last item")
    case "": return tr("待确认", "To confirm")
    default: return key
    }
}

func memory(_ bytes: Double?) -> String {
    guard let bytes else { return tr("未知", "Unknown") }
    return String(format: "%.2f GiB", bytes / 1_073_741_824)
}

func seconds(_ value: Double?) -> String {
    guard let value else { return tr("未测", "Untested") }
    return String(format: tr("%.2f 秒", "%.2f s"), value)
}

func duration(_ value: Double) -> String {
    let formatter = DateComponentsFormatter()
    formatter.unitsStyle = .abbreviated
    formatter.allowedUnits = [.hour, .minute, .second]
    formatter.maximumUnitCount = 2
    return formatter.string(from: max(0, value)) ?? tr("未知", "Unknown")
}
