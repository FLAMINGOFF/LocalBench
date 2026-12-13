import AppKit
import BenchCore
import SwiftUI
import UserNotifications

extension Workspace {
    func fetchInsights() async {
        do {
            insights = try await cli.query(Insights.self, at: executable, args: ["insights", "--language", language])
            insightsError = nil
        } catch {
            insights = nil
            insightsError = error.localizedDescription
        }
    }

    func readDiscovery() async throws {
        discovered = try await cli.query([Discovery].self, at: executable, args: ["lab-discover"])
        models = discovered.filter { ["mlx", "ollama"].contains($0.backend) }.flatMap { result in
            result.models.map { Model(name: $0, backend: result.backend) }
        }
    }

    func discover() {
        perform { [self] in try await readDiscovery() }
    }

    func selectLab(_ backend: LabBackend, model: String? = nil, url: String? = nil) {
        var draft = LabDraft()
        draft.choose(backend)
        if let url { draft.endpoint = url }
        if let model {
            draft.models = []
            draft.add(model)
        }
        labDiscovered = discovered.first { $0.backend == backend.rawValue }?.models ?? []
        labDraft = draft
        labTab = .setup
        page = .lab
    }

    func favorite(_ model: String) {
        let source = labDraft.backend
        let endpoint = labDraft.endpoint
        if let i = library.favorites.firstIndex(where: {
            $0.backend == source && $0.model == model && $0.endpoint == endpoint
        }) {
            library.favorites.remove(at: i)
        } else {
            let entry = LabPeer(backend: source, model: model, endpoint: endpoint)
            if entry.valid { library.favorites.append(entry) }
        }
    }

    func restore(_ plan: SavedPlan) {
        if let lab = plan.lab {
            labDraft = lab
            labDiscovered = []
            labTab = .setup
            page = .lab
        } else if let classic = plan.classic {
            draft = classic
            page = .plan
        }
    }

    var appVersion: String {
        if Bundle.main.bundleIdentifier == "com.flamingoff.LocalBench",
           let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String {
            return version
        }
        return device?.version ?? "0.5.0"
    }

    func checkVersion() {
        guard !checkingVersion else { return }
        checkingVersion = true
        versionMessage = nil
        Task {
            defer { checkingVersion = false }
            let config = URLSessionConfiguration.ephemeral
            config.httpCookieStorage = nil
            config.urlCredentialStorage = nil
            config.timeoutIntervalForRequest = 12
            let session = URLSession(configuration: config, delegate: NoRedirects(), delegateQueue: nil)
            defer { session.finishTasksAndInvalidate() }
            do {
                let url = URL(string: "https://api.github.com/repos/FLAMINGOFF/LocalBench/releases/latest")!
                var request = URLRequest(url: url)
                request.setValue("LocalBench", forHTTPHeaderField: "User-Agent")
                let (data, response) = try await session.data(for: request)
                guard (response as? HTTPURLResponse)?.statusCode == 200, data.count < 2_000_000
                else { throw URLError(.badServerResponse) }
                let release = try decode(PublishedVersion.self, from: data)
                guard release.releaseURL != nil else { throw URLError(.cannotParseResponse) }
                update = release.isNewer(than: appVersion) ? release : nil
                versionMessage = update == nil ? tr("当前已是最新版本。", "You are up to date.") : nil
            } catch {
                versionMessage = tr("无法检查版本，请稍后重试。", "Could not check for updates. Please try again later.")
            }
        }
    }

    func setNotifications(_ enable: Bool) {
        notificationMessage = nil
        UserDefaults.standard.set(false, forKey: "notifyOnCompletion")
        guard enable else { return }
        guard Bundle.main.bundleURL.pathExtension == "app" else {
            notificationMessage = tr("请从应用程序包启动以启用系统通知。", "Launch the app bundle to enable system notifications.")
            return
        }
        Task {
            let center = UNUserNotificationCenter.current()
            if (try? await center.requestAuthorization(options: [.alert, .sound])) == true {
                UserDefaults.standard.set(true, forKey: "notifyOnCompletion")
                notificationMessage = tr("已启用运行结束通知。", "Run notifications enabled.")
            } else {
                notificationMessage = tr("请在系统设置的通知面板允许 LocalBench。", "Allow LocalBench notifications in System Settings.")
            }
        }
    }

    func notifyCompletion(status: String) {
        guard Bundle.main.bundleURL.pathExtension == "app",
              UserDefaults.standard.bool(forKey: "notifyOnCompletion") else { return }
        let content = UNMutableNotificationContent()
        content.title = "LocalBench"
        content.body = tr("本地评测已结束 · ", "Local benchmark finished · ") + label(status)
        content.sound = .default
        let request = UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil)
        UNUserNotificationCenter.current().add(request, withCompletionHandler: nil)
    }
}

private final class NoRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

@MainActor
struct MenuIndicator: View {
    @ObservedObject var app: Workspace

    var body: some View {
        if app.running && app.page == .hardware {
            Text("LB …")
        } else if app.running {
            let lab = app.page == .lab
            let done = lab ? app.labLive.completed : app.live.completed
            let total = lab ? app.labLive.total : (app.live.total ?? 0)
            Text(total > 0 ? "LB \(done)/\(total)" : "LB …")
        } else {
            Image(systemName: "chart.bar.xaxis").accessibilityLabel("LocalBench")
        }
    }
}

@MainActor
struct StatusPanel: View {
    @EnvironmentObject var app: Workspace
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("LocalBench").font(.headline)
            if app.running && app.page == .hardware {
                Text(tr("AI 体检", "AI checkup"))
                Button(tr("停止", "Stop"), role: .destructive) { app.signal(stop: true) }
            } else if app.running {
                let lab = app.page == .lab
                let current = lab ? labTitle(app.labLive.suite) : label(app.live.phase)
                Text(current.isEmpty ? tr("正在准备…", "Preparing…") : current)
                let done = lab ? app.labLive.completed : app.live.completed
                let total = lab ? app.labLive.total : (app.live.total ?? 0)
                if total > 0 { ProgressView(value: Double(done), total: Double(total)) }
                Button(tr("停止评测", "Stop test"), role: .destructive) {
                    if lab { app.stopLab() } else { app.signal(stop: true) }
                }
            } else {
                Text(app.busy ? tr("正在处理…", "Working…") : tr("空闲", "Idle")).foregroundStyle(.secondary)
            }
            if let deadline = app.sleepDeadline { SleepCountdown(deadline: deadline) }
            Divider()
            Button(tr("显示主窗口", "Show main window")) {
                openWindow(id: "main")
                NSApp.activate(ignoringOtherApps: true)
            }
        }.frame(width: 235).padding()
    }
}
