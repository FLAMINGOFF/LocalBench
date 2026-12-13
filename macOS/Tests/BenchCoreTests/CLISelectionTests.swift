import BenchCore
import XCTest

final class CLISelectionTests: XCTestCase {
    func testBundlePriorityAndStalePreferences() throws {
        let manager = FileManager.default
        let root = manager.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? manager.removeItem(at: root) }
        let bundle = root.appendingPathComponent("Local Bench.app")
        let bundled = bundle.appendingPathComponent("Contents/MacOS/localbench")
        let external = root.appendingPathComponent("external bin/localbench")
        for file in [bundled, external] {
            try manager.createDirectory(at: file.deletingLastPathComponent(),
                                        withIntermediateDirectories: true)
            try Data().write(to: file)
            try manager.setAttributes([.posixPermissions: 0o755], ofItemAtPath: file.path)
        }
        func resolve(_ path: String? = nil) -> CLISelection {
            CLISelection.resolve(selectedPath: path, bundleURL: bundle,
                                 searchPath: external.deletingLastPathComponent().path)
        }

        XCTAssertEqual(resolve().source, .bundled)
        XCTAssertEqual(resolve().path, bundled.path)
        XCTAssertEqual(resolve(external.path).source, .selected)
        XCTAssertEqual(resolve(external.path).path, external.path)
        XCTAssertEqual(resolve("/missing/localbench").source, .bundled)
        XCTAssertEqual(resolve("./relative/localbench").source, .bundled)
        XCTAssertEqual(resolve(root.path).source, .bundled)
        XCTAssertEqual(resolve(bundled.path).source, .bundled)
        try manager.setAttributes([.posixPermissions: 0o600], ofItemAtPath: external.path)
        XCTAssertEqual(resolve(external.path).source, .bundled)

        try manager.setAttributes([.posixPermissions: 0o755], ofItemAtPath: external.path)
        let oldUI = bundled.deletingLastPathComponent().appendingPathComponent("LocalBench")
        let legacy = CLISelection.resolve(bundleURL: bundle,
                                          searchPath: external.deletingLastPathComponent().path,
                                          appExecutable: oldUI)
        XCTAssertEqual(legacy.source, .searchPath)
        XCTAssertEqual(legacy.path, external.path)

        try manager.removeItem(at: bundled)
        XCTAssertEqual(resolve().source, .searchPath)
        XCTAssertEqual(resolve().path, external.path)
    }

    @MainActor
    func testBundledProcessCanRunWithSpacesInPaths() async throws {
        let manager = FileManager.default
        let root = manager.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? manager.removeItem(at: root) }
        let bundle = root.appendingPathComponent("Local Bench.app")
        let child = bundle.appendingPathComponent("Contents/MacOS/localbench")
        let work = root.appendingPathComponent("Application Support/LocalBench")
        try manager.createDirectory(at: work, withIntermediateDirectories: true)
        try manager.createDirectory(at: child.deletingLastPathComponent(),
                                    withIntermediateDirectories: true)
        try manager.createSymbolicLink(at: child, withDestinationURL: URL(fileURLWithPath: "/bin/echo"))
        let chosen = CLISelection.resolve(bundleURL: bundle)
        XCTAssertEqual(chosen.source, .bundled)
        let cli = CLI()
        XCTAssertNil(cli.workingDirectory)
        cli.workingDirectory = work
        let output = try await cli.invoke(chosen.path, args: ["hello Mac"])
        XCTAssertEqual(String(decoding: output, as: UTF8.self), "hello Mac --json\n")
    }
}
