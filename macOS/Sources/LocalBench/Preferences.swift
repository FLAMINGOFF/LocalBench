import BenchCore
import SwiftUI

@MainActor
struct PreferencesPage: View {
    @EnvironmentObject var app: Workspace
    @AppStorage("automaticUpdates") private var updates = false
    @AppStorage("menuExtra") private var menu = true
    @AppStorage("notifyOnCompletion") private var notifications = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Text(tr("设置与诊断", "Settings & diagnostics")).font(.largeTitle.bold())
                Panel(tr("应用偏好", "Preferences"), icon: "gearshape") {
                    Picker(tr("语言", "Language"), selection: $app.language) {
                        Text("简体中文").tag("zh")
                        Text("English").tag("en")
                        Text("日本語").tag("ja")
                        Text("한국어").tag("ko")
                    }.pickerStyle(.segmented).frame(maxWidth: 460)
                    Toggle(tr("在菜单栏显示状态", "Show status in menu bar"), isOn: $menu)
                    Toggle(tr("评测结束时发送本机通知", "Send a local notification when a run finishes"), isOn: Binding(
                        get: { notifications }, set: { app.setNotifications($0) }
                    ))
                    if let message = app.notificationMessage { Text(message).foregroundStyle(.secondary) }
                    Button(tr("重新显示入门引导", "Show the getting started guide")) {
                        UserDefaults.standard.set(false, forKey: "guideViewed")
                        let defaults = UserDefaults.standard
                        let hidden = HomeTile.hidden(defaults.string(forKey: "dashboardHidden") ?? "")
                        defaults.set(hidden.subtracting([.guide]).map(\.rawValue).joined(separator: ","), forKey: "dashboardHidden")
                        app.showGuide = true
                        app.page = .home
                    }
                }
                DashboardPreferences()
                Panel(tr("运行环境", "Runtime environment"), icon: "stethoscope") {
                    LabeledContent(tr("命令行", "Command line"), value: app.cliLabel)
                    Text(app.executable).font(.caption.monospaced()).textSelection(.enabled)
                    if let d = app.device {
                        LabeledContent(tr("系统", "System"), value: d.os ?? "—")
                        LabeledContent("MLX-LM", value: d.mlxLm ?? tr("未检测到", "Not found"))
                        LabeledContent("Ollama", value: availability(d.ollama))
                        LabeledContent("llama-server", value: availability(d.llamaServer))
                        LabeledContent("Docker", value: availability(d.docker))
                        LabeledContent("SQLite", value: d.sqlite ?? "—")
                        Text(tr("可执行文件存在不代表服务正在运行。Docker 仅用于启用隔离判题的测试。", "An installed executable does not guarantee a running service. Docker is only required for isolated code grading."))
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    HStack {
                        Button(tr("重新检测", "Check again")) { app.refresh() }
                        Button(tr("选择命令行程序…", "Choose CLI…")) { app.chooseExecutable() }
                        if app.selection.source == .selected {
                            Button(tr("恢复默认命令行", "Restore default CLI")) { app.restoreDefaultCLI() }
                        }
                    }
                }
                DiscoveryPanel()
                PowerPreferences()
                DiagnosticsPanel()
                Panel("LocalBench v" + app.appVersion, icon: "arrow.down.circle") {
                    SignedUpdateSettings()
                    Text(tr("检查更新时会连接 GitHub 的 LocalBench 发布页接口。仅查询版本信息，不上传模型或成绩。", "Checks GitHub’s LocalBench releases API for version information only. Model names and results stay on this Mac."))
                        .foregroundStyle(.secondary)
                    Toggle(tr("启动时自动检查更新", "Check for updates on launch"), isOn: $updates)
                        .onChange(of: updates) { value in if value { app.checkVersion() } }
                    HStack {
                        Button(tr("立即检查", "Check now")) { app.checkVersion() }.disabled(app.checkingVersion)
                        if app.checkingVersion { ProgressView().controlSize(.small) }
                        if let message = app.versionMessage { Text(message) }
                        if let release = app.update, let url = release.releaseURL {
                            Link(tr("查看版本 ", "View version ") + release.tagName, destination: url)
                        }
                    }
                    if let release = app.update { UpdateInstaller(release: release) }
                }
            }.padding(22).disabled(app.busy)
        }
    }

    private func availability(_ state: Bool?) -> String {
        guard let state else { return tr("未知", "Unknown") }
        return state ? tr("已检测到", "Detected") : tr("未检测到", "Not found")
    }
}
