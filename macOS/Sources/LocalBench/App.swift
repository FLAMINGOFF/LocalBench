import AppKit
import BenchCore
import SwiftUI

@main
@MainActor
struct LocalBenchApp: App {
    @NSApplicationDelegateAdaptor(Workspace.self) private var workspace

    @AppStorage("menuExtra") private var menuExtra = true

    var body: some Scene {
        Window("LocalBench", id: "main") {
            Dashboard()
                .environmentObject(workspace)
                .environment(\.locale, Locale(identifier: workspace.language))
                .id(workspace.language)
                .frame(minWidth: 1000, minHeight: 670)
                .tint(.teal)
        }
        .defaultSize(width: 1160, height: 820)
        .windowResizability(.contentMinSize)

        MenuBarExtra(isInserted: $menuExtra) {
            StatusPanel().environmentObject(workspace)
        } label: {
            MenuIndicator(app: workspace)
        }.menuBarExtraStyle(.window)
    }
}

@MainActor
struct Dashboard: View {
    @EnvironmentObject var app: Workspace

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
                    route(.home, tr("首页", "Home"), "house")
                    route(.hardware, tr("芯片与趋势", "Chips & trends"), "cpu")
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
                    if !app.live.run.isEmpty || (app.running && app.page != .lab) {
                        Button {
                            app.page = .progress
                        } label: {
                            Label(tr("运行进度", "Progress"), systemImage: "waveform.path.ecg")
                        }.buttonStyle(.plain).disabled(app.busy && app.page == .lab)
                    }
                    route(.preferences, tr("设置与诊断", "Settings & diagnostics"), "gearshape")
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
                .listStyle(.sidebar)
                Divider()
                HStack {
                    Button(app.language == "zh" ? "EN" : "中文") {
                        app.language = app.language == "zh" ? "en" : "zh"
                    }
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
                switch app.page {
                case .home: HomePage()
                case .hardware: HardwarePage()
                case .preferences: PreferencesPage()
                case .lab: LabPage()
                case .plan: Planner()
                case .progress: ProgressPage()
                case .report:
                    if let report = app.report { ReportPage(report: report).id(report.run) }
                }
            }
            .background(Color(nsColor: .windowBackgroundColor))
        }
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
                Text(title).font(.headline)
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
    let names: [String: String] = [
        "ok": tr("可尝试", "Ready"), "high": tr("高风险", "High risk"), "near": tr("接近上限", "Near limit"), "blocked": tr("阻止", "Blocked"),
        "pass": tr("通过", "Pass"), "fail": tr("未通过", "Fail"), "unverified": tr("未验证", "Unverified"), "untested": tr("未测", "Untested"),
        "na": tr("不适用", "N/A"), "complete": tr("已完成", "Complete"), "completed": tr("已完成", "Complete"), "incomplete": tr("未完成", "Incomplete"),
        "paused": tr("暂停", "Paused"), "stopped": tr("已停止", "Stopped"), "interrupted": tr("已中断", "Interrupted"), "running": tr("运行中", "Running"),
        "error": tr("错误", "Error"), "partial": tr("部分完成", "Partial"), "scheduled": tr("待执行", "Scheduled"), "expired": tr("已过期", "Expired"), "failed": tr("故障", "Failed"), "cancelled": tr("已取消", "Cancelled"),
        "first": tr("首跑", "First run"), "warmup": tr("预热", "Warmup"), "short": tr("短测", "Short test"), "zh": tr("中文", "Chinese"), "python": "Python",
        "document": tr("同文档测速", "Same-document speed"), "retrieval": tr("长文检索", "Long context"), "soak": tr("持续测试", "Endurance"), "done": tr("完成", "Done"), "skipped": tr("跳过", "Skipped"),
        "dispatch": tr("派题", "Dispatch"), "result": tr("判定完成", "Graded"), "verified": tr("已验证", "Verified"), "prefill": tr("读入", "Prefill"),
        "session_start": tr("启动", "Starting"), "session_end": tr("运行结束", "Run ended"), "first_text": tr("收到正文", "First text"),
        "soak_start": tr("持续测试开始", "Endurance started"), "soak_end": tr("持续测试结束", "Endurance ended"), "locked": tr("已锁定", "Locked"),
        "normal": tr("正常", "Normal"), "warning": tr("预警", "Warning"), "critical": tr("紧急", "Critical"), "pending": tr("待判", "Pending"),
        "tail": tr("等待最后一题", "Waiting for last item"), "soak_tail": tr("等待最后一题", "Waiting for last item"), "": tr("待确认", "To confirm")
    ]
    return names[key] ?? key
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
