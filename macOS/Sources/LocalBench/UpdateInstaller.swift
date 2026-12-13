import AppKit
import BenchCore
import CryptoKit
import SwiftUI

/// A user-initiated download. An ad hoc signature cannot establish publisher identity.
@MainActor
struct UpdateInstaller: View {
    let release: PublishedVersion
    @EnvironmentObject private var app: Workspace
    @State private var downloading = false
    @State private var message: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            Button(tr("下载并安装更新…", "Download and install…")) {
                Task { await download() }
            }.disabled(downloading || app.busy)
            if downloading { ProgressView().controlSize(.small) }
            if let message { Text(message).font(.caption).textSelection(.enabled) }
        }
    }

    private func download() async {
        guard !downloading, release.isNewer(than: app.appVersion),
              release.releaseURL != nil else { return }
        downloading = true
        message = nil
        defer { downloading = false }
        do {
            let tag = release.tagName
            let location = try await Updater.download(tag)
            guard !app.busy else {
                NSWorkspace.shared.activateFileViewerSelecting([location])
                return
            }
            let original = Bundle.main.bundleURL
            let team = try? await Task.detached { try Updater.teamID(original) }.value
            if let team, !team.isEmpty, FileManager.default.isWritableFile(atPath: original.deletingLastPathComponent().path) {
                let alert = NSAlert()
                alert.messageText = tr("安装更新并退出 LocalBench？", "Install the update and quit LocalBench?")
                alert.informativeText = tr("签名及发布者验证通过后替换应用。请重新打开 LocalBench。", "The app is replaced only after verifying its signature and publisher. Reopen LocalBench afterwards.")
                alert.addButton(withTitle: tr("安装并退出", "Install and quit"))
                alert.addButton(withTitle: tr("取消", "Cancel"))
                guard alert.runModal() == .alertFirstButtonReturn, !app.busy else { return }
                app.perform {
                    try await Task.detached {
                        try Updater.replace(original, using: location, version: tag, team: team)
                    }.value
                    NSApp.terminate(nil)
                }
            } else {
                message = tr("已核验 SHA-256。将磁盘映像内的应用拖到「应用程序」并替换原版本。",
                             "SHA-256 verified. Drag the app from the disk image into Applications to replace it.")
                if !NSWorkspace.shared.open(location) {
                    NSWorkspace.shared.activateFileViewerSelecting([location])
                }
            }
        } catch {
            message = tr("下载或验证失败，未安装更新。请检查网络或前往 GitHub Releases。",
                         "Download or verification failed. Check your connection or visit GitHub Releases.")
        }
    }
}

enum Updater {
    private struct Metadata: Decodable {
        let tag_name: String
        let draft, prerelease: Bool
        let assets: [Asset]
        struct Asset: Decodable {
            let name, digest: String?
            let size: Int
        }
    }

    enum Failure: Error { case invalid }

    static func download(_ tag: String) async throws -> URL {
        guard tag.range(of: #"^v[0-9]+\.[0-9]+\.[0-9]+$"#, options: .regularExpression) != nil else {
            throw Failure.invalid
        }
        let name = "LocalBench-arm64.dmg"
        let api = URL(string: "https://api.github.com/repos/FLAMINGOFF/LocalBench/releases/tags/" + tag)!
        let asset = URL(string: "https://github.com/FLAMINGOFF/LocalBench/releases/download/" + tag + "/" + name)!
        let config = URLSessionConfiguration.ephemeral
        config.httpCookieStorage = nil
        config.urlCredentialStorage = nil
        config.timeoutIntervalForResource = 600
        let session = URLSession(configuration: config)
        defer { session.finishTasksAndInvalidate() }
        let (json, reply) = try await session.data(from: api)
        guard (reply as? HTTPURLResponse)?.statusCode == 200, reply.url == api, json.count < 2_000_000
        else { throw Failure.invalid }
        let meta = try JSONDecoder().decode(Metadata.self, from: json)
        guard !meta.draft, !meta.prerelease, meta.tag_name == tag,
              let dmg = meta.assets.first(where: { $0.name == name }),
              let expected = dmg.digest, (1...1_073_741_824).contains(dmg.size) else { throw Failure.invalid }
        let (file, response) = try await session.download(from: asset)
        guard (response as? HTTPURLResponse)?.statusCode == 200,
              response.url?.scheme == "https", let host = response.url?.host,
              host == "github.com" || host.hasSuffix(".githubusercontent.com"),
              try file.resourceValues(forKeys: [.fileSizeKey]).fileSize == dmg.size
        else { throw Failure.invalid }
        let source = try FileHandle(forReadingFrom: file)
        defer { try? source.close() }
        var hasher = SHA256()
        while let bytes = try source.read(upToCount: 1_048_576), !bytes.isEmpty { hasher.update(data: bytes) }
        let digest = hasher.finalize().map { String(format: "%02x", $0) }.joined()
        guard expected == "sha256:" + digest else { throw Failure.invalid }
        let fm = FileManager.default
        let dir = try fm.url(for: .downloadsDirectory, in: .userDomainMask, appropriateFor: nil, create: true)
        let target = dir.appendingPathComponent("LocalBench-\(tag)-\(UUID().uuidString.prefix(6)).dmg")
        try fm.moveItem(at: file, to: target)
        return target
    }

    @discardableResult
    private static func run(_ tool: String, _ arguments: [String]) throws -> String {
        let process = Process()
        let output = Pipe()
        process.executableURL = URL(fileURLWithPath: tool)
        process.arguments = arguments
        process.standardOutput = output
        process.standardError = output
        process.standardInput = FileHandle.nullDevice
        try process.run()
        let data = output.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else { throw Failure.invalid }
        return String(decoding: data, as: UTF8.self)
    }

    static func teamID(_ app: URL) throws -> String {
        let details = try run("/usr/bin/codesign", ["-dv", "--verbose=4", app.path])
        guard details.contains("Authority=Developer ID Application:"),
              let line = details.split(separator: "\n").first(where: { $0.hasPrefix("TeamIdentifier=") })
        else { throw Failure.invalid }
        let id = String(line.dropFirst("TeamIdentifier=".count))
        guard id.range(of: #"^[A-Z0-9]{10}$"#, options: .regularExpression) != nil else { throw Failure.invalid }
        return id
    }

    static func replace(_ app: URL, using image: URL, version: String, team: String) throws {
        let fm = FileManager.default
        let mount = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at: mount, withIntermediateDirectories: false)
        defer { _ = rmdir(mount.path) }
        try run("/usr/bin/hdiutil", ["attach", "-readonly", "-nobrowse", "-mountpoint", mount.path, image.path])
        defer { _ = try? run("/usr/bin/hdiutil", ["detach", mount.path]) }
        let staging = try fm.url(for: .itemReplacementDirectory, in: .userDomainMask, appropriateFor: app, create: true)
        defer { try? fm.removeItem(at: staging) }
        let copy = staging.appendingPathComponent("LocalBench.app")
        try fm.copyItem(at: mount.appendingPathComponent("LocalBench.app"), to: copy)
        guard try copy.resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink == false,
              try teamID(copy) == team, let bundle = Bundle(url: copy),
              bundle.bundleIdentifier == "com.flamingoff.LocalBench",
              let actual = bundle.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String,
              "v" + actual == version else { throw Failure.invalid }
        try run("/usr/bin/codesign", ["--verify", "--deep", "--strict", copy.path])
        try run("/usr/sbin/spctl", ["--assess", "--type", "execute", copy.path])
        _ = try fm.replaceItemAt(app, withItemAt: copy)
    }
}
