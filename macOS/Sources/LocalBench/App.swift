import AppKit
import BenchCore
import SwiftUI

@main
@MainActor
struct LocalBenchApp: App {
    @NSApplicationDelegateAdaptor(Workspace.self) private var workspace

    var body: some Scene {
        Window("LocalBench", id: "main") {
            Dashboard()
                .environmentObject(workspace)
                .frame(minWidth: 1000, minHeight: 670)
                .tint(.teal)
        }
        .defaultSize(width: 1160, height: 820)
        .windowResizability(.contentMinSize)
    }
}

@MainActor
struct Dashboard: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        NavigationSplitView {
            VStack(spacing: 0) {
                List {
                    Button {
                        app.page = .lab
                        if app.labTab != .community { app.refreshLabHistory() }
                    } label: {
                        Label("评测实验室", systemImage: "testtube.2")
                            .font(.headline).foregroundStyle(.teal)
                    }
                    .buttonStyle(.plain)
                    .disabled(app.busy)
                    .listRowBackground(app.page == .lab ? Color.teal.opacity(0.15) : Color.clear)
                    Button {
                        app.page = .plan
                    } label: {
                        Label("测试计划", systemImage: "slider.horizontal.3").font(.headline)
                    }
                    .buttonStyle(.plain)
                    .disabled(app.busy)
                    .listRowBackground(app.page == .plan ? Color.teal.opacity(0.15) : Color.clear)
                    if !app.live.run.isEmpty || (app.running && app.page != .lab) {
                        Button {
                            app.page = .progress
                        } label: {
                            Label("运行进度", systemImage: "waveform.path.ecg")
                        }.buttonStyle(.plain).disabled(app.busy && app.page == .lab)
                    }
                    Section("运行历史") {
                        if app.history.isEmpty {
                            Text("暂无记录").foregroundStyle(.secondary)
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
                                    Text((item.synthetic == true ? "合成 · " : "") + item.created)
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
                    Menu {
                        Button("选择命令行程序…") { app.chooseExecutable() }
                        if app.selection.source == .selected {
                            Button("恢复默认命令行") { app.restoreDefaultCLI() }
                        }
                    } label: {
                        Label(app.cliLabel, systemImage: "terminal")
                    }.help(app.executable).fixedSize()
                    Spacer()
                    Button { app.refresh() } label: {
                        Label("刷新", systemImage: "arrow.clockwise").labelStyle(.iconOnly)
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
                            Label("关闭提示", systemImage: "xmark").labelStyle(.iconOnly)
                        }.buttonStyle(.plain)
                    }.padding().background(.orange.opacity(0.1))
                }
                if app.busy && !app.running { ProgressView().progressViewStyle(.linear) }
                switch app.page {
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
    let names = [
        "ok": "可尝试", "high": "高风险", "near": "接近上限", "blocked": "阻止",
        "pass": "通过", "fail": "未通过", "unverified": "未验证", "untested": "未测",
        "na": "不适用", "complete": "已完成", "completed": "已完成", "incomplete": "未完成",
        "paused": "暂停", "stopped": "已停止", "interrupted": "已中断", "running": "运行中",
        "error": "错误", "partial": "部分完成", "scheduled": "待执行", "expired": "已过期", "failed": "故障", "cancelled": "已取消",
        "first": "首跑", "warmup": "预热", "short": "短测", "zh": "中文", "python": "Python",
        "document": "同文档测速", "retrieval": "长文检索", "soak": "持续测试", "done": "完成", "skipped": "跳过",
        "dispatch": "派题", "result": "判定完成", "verified": "已验证", "prefill": "读入",
        "session_start": "启动", "session_end": "运行结束", "first_text": "收到正文",
        "soak_start": "持续测试开始", "soak_end": "持续测试结束", "locked": "已锁定",
        "normal": "正常", "warning": "预警", "critical": "紧急", "pending": "待判",
        "tail": "等待最后一题", "soak_tail": "等待最后一题", "": "待确认"
    ]
    return names[key] ?? key
}

func memory(_ bytes: Double?) -> String {
    guard let bytes else { return "未知" }
    return String(format: "%.2f GiB", bytes / 1_073_741_824)
}

func seconds(_ value: Double?) -> String {
    guard let value else { return "未测" }
    return String(format: "%.2f 秒", value)
}

func duration(_ value: Double) -> String {
    let formatter = DateComponentsFormatter()
    formatter.unitsStyle = .abbreviated
    formatter.allowedUnits = [.hour, .minute, .second]
    formatter.maximumUnitCount = 2
    return formatter.string(from: max(0, value)) ?? "未知"
}
