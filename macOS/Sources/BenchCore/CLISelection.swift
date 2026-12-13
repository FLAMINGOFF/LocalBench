import Foundation

/// Resolve a user-selected executable first. An app can move, so never persist its internal path.
public struct CLISelection: Equatable {
    public enum Source: Equatable {
        case bundled, selected, searchPath, missing
    }

    public let path: String
    public let source: Source

    public static func resolve(
        selectedPath: String? = nil,
        bundleURL: URL = Bundle.main.bundleURL,
        searchPath: String = ProcessInfo.processInfo.environment["PATH"] ?? "",
        appExecutable: URL? = Bundle.main.executableURL
    ) -> CLISelection {
        let manager = FileManager.default
        let bundled = bundleURL.appendingPathComponent("Contents/MacOS/localbench").path
        let app = appExecutable?.resolvingSymlinksInPath().path

        func usable(_ path: String) -> Bool {
            guard path.hasPrefix("/"), manager.isExecutableFile(atPath: path) else { return false }
            let file = URL(fileURLWithPath: path).resolvingSymlinksInPath()
            guard (try? file.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true
            else { return false }
            // Older builds were named LocalBench, which aliases localbench on standard APFS.
            if let app, file.path.caseInsensitiveCompare(app) == .orderedSame { return false }
            return true
        }

        if let selectedPath, selectedPath != bundled, usable(selectedPath) {
            return CLISelection(path: selectedPath, source: .selected)
        }
        if usable(bundled) {
            return CLISelection(path: bundled, source: .bundled)
        }
        let home = manager.homeDirectoryForCurrentUser.path
        let standard = ["\(home)/.local/bin", "/opt/homebrew/bin", "/usr/local/bin"]
        let roots = searchPath.components(separatedBy: ":") + standard
        for root in roots where root.hasPrefix("/") {
            let path = URL(fileURLWithPath: root).appendingPathComponent("localbench").path
            if usable(path) { return CLISelection(path: path, source: .searchPath) }
        }
        return CLISelection(path: "\(home)/.local/bin/localbench", source: .missing)
    }
}
