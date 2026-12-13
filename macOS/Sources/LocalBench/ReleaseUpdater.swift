import BenchCore
import SwiftUI
#if canImport(Sparkle)
import Sparkle
#endif

/// Only link Sparkle when this build was made with a pinned Ed25519 public key.
@MainActor
enum ReleaseUpdater {
    #if canImport(Sparkle)
    private static var controller: SPUStandardUpdaterController?
    #endif

    static func configure() {
        #if canImport(Sparkle)
        let info = Bundle.main.infoDictionary
        guard controller == nil, let key = info?["SUPublicEDKey"] as? String,
              Data(base64Encoded: key)?.count == 32, info?["SUFeedURL"] != nil else { return }
        controller = SPUStandardUpdaterController(startingUpdater: true, updaterDelegate: nil, userDriverDelegate: nil)
        #endif
    }

    #if canImport(Sparkle)
    static func check() {
        configure()
        controller?.checkForUpdates(nil)
    }
    static func schedule(_ value: Bool) {
        configure()
        controller?.updater.automaticallyChecksForUpdates = value
    }
    #endif
}

@MainActor
struct SignedUpdateSettings: View {
    #if canImport(Sparkle)
    @AppStorage("SUEnableAutomaticChecks") private var checks = false
    #endif

    var body: some View {
        #if canImport(Sparkle)
        Toggle(tr("定期检查 Sparkle 签名更新", "Periodically check for signed Sparkle updates"), isOn: $checks)
            .onChange(of: checks) { value in ReleaseUpdater.schedule(value) }
        Button(tr("检查签名更新…", "Check for signed updates…")) { ReleaseUpdater.check() }
        #else
        Label(tr("此构建仅支持校验后手动安装。", "This build requires manual installation after verification."),
              systemImage: "checkmark.shield").font(.caption).foregroundStyle(.secondary)
        #endif
    }
}
