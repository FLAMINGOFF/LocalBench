import BenchCore
import Foundation
import XCTest

final class ExperimentTests: XCTestCase {
    func testSupportedSuitesAndCrossRuntimeArguments() {
        XCTAssertTrue(LabSuite.allCases.allSatisfy { LabBackend.demo.supports($0) })
        XCTAssertFalse(LabBackend.mlx.supports(.memory))
        XCTAssertFalse(LabBackend.ollama.supports(.stress))
        XCTAssertTrue(LabBackend.gguf.supports(.startup))
        XCTAssertFalse(LabBackend.gguf.supports(.embedding))
        XCTAssertFalse(LabBackend.omlx.supports(.startup))
        XCTAssertTrue(LabBackend.omlx.supports(.reranker))

        var draft = LabDraft()
        draft.choose(.mlx)
        draft.add("/Users/example/model")
        draft.experiments.autoRuntime = true
        draft.experiments.peers = [LabPeer(backend: .lmstudio, model: "test model")]
        XCTAssertNil(draft.issue)
        XCTAssertTrue(draft.arguments.contains("--auto-runtime"))
        XCTAssertTrue(draft.arguments.contains("lmstudio=test model"))
        XCTAssertTrue(draft.arguments.contains("lmstudio=http://127.0.0.1:1234/v1"))
        draft.experiments.peers[0].endpoint = "https://remote.example.org/v1"
        XCTAssertNotNil(draft.issue)
        draft.choose(.demo)
        XCTAssertTrue(draft.experiments.peers.isEmpty)
        XCTAssertFalse(draft.experiments.autoRuntime)
    }

    func testSweepLimitsAndArguments() {
        var draft = LabDraft()
        draft.suites = [.stress, .soak, .custom]
        draft.dataset = "/tmp/my questions.jsonl"
        draft.experiments.contexts = "2048, 4096"
        draft.experiments.kvTypes = ["q8_0", "f16"]
        draft.experiments.concurrencies = "1,2,4"
        draft.experiments.duration = 20
        draft.experiments.limit = 0
        draft.experiments.draft = "demo:small"
        XCTAssertNil(draft.issue)
        let command = draft.arguments.joined(separator: " ")
        for flag in ["--duration 20", "--limit 0", "--contexts 2048,4096", "--concurrencies 1,2,4",
                     "--draft demo:small", "--kv-types f16,q8_0"] {
            XCTAssertTrue(command.contains(flag))
        }
        for format in LabExperiments.formats {
            draft.experiments.format = format
            XCTAssertTrue(draft.arguments.contains(format))
        }
        draft.experiments.concurrencies = "1,1"
        XCTAssertNotNil(draft.issue)
        draft.experiments.concurrencies = "1,17"
        XCTAssertNotNil(draft.issue)
        draft.suites = [.performance]
        XCTAssertFalse(draft.arguments.contains("--concurrencies"))
        XCTAssertFalse(draft.arguments.contains("--format"))
        XCTAssertFalse(draft.arguments.contains("--duration"))
        draft.experiments.contexts = "1024,4096"
        draft.outputTokens = 1000
        XCTAssertNotNil(draft.issue)
        draft.outputTokens = 128
        draft.experiments.contexts = "8192,"
        XCTAssertNotNil(draft.issue)
        draft.experiments.contexts = "8192,16384"
        XCTAssertNil(draft.issue)
    }

    func testLocalPresetAndFavoriteRoundTrip() throws {
        let domain = "LocalBenchTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: domain))
        defer { defaults.removePersistentDomain(forName: domain) }
        var library = PersonalLibrary()
        var draft = LabDraft()
        draft.experiments.limit = 15
        draft.experiments.contexts = "1024,2048"
        library.favorites = [LabPeer(backend: .omlx, model: "Local model")]
        library.plans = [SavedPlan(name: "Lab", lab: draft), SavedPlan(name: "Classic", classic: .demo)]
        library.save(defaults)
        let saved = PersonalLibrary.load(defaults)
        XCTAssertEqual(saved.favorites, library.favorites)
        XCTAssertEqual(saved.plans.first?.lab, draft)
        XCTAssertEqual(saved.plans.last?.classic, Draft.demo)
    }

    func testVersionOrderingAndFixedReleaseDestination() throws {
        func release(_ tag: String) throws -> PublishedVersion {
            let data = try JSONSerialization.data(withJSONObject: ["tag_name": tag])
            return try decode(PublishedVersion.self, from: data)
        }
        let latest = try release("v0.10.0")
        XCTAssertTrue(latest.isNewer(than: "0.9.1"))
        XCTAssertFalse(latest.isNewer(than: "0.10.0"))
        XCTAssertEqual(latest.releaseURL?.absoluteString, "https://github.com/FLAMINGOFF/LocalBench/releases/tag/v0.10.0")
        for tag in ["v0.4.0-beta", "0.5.1/../other", "v1.2.", "v0.4.0?query", "https://example.org"] {
            XCTAssertNil(try release(tag).releaseURL)
        }
    }

    @MainActor
    func testDemoMatrixAndEnglishExportThroughCLI() async throws {
        let env = ProcessInfo.processInfo.environment
        guard let executable = env["LOCALBENCH_CLI"], env["LOCALBENCH_HOME"] != nil else {
            throw XCTSkip("Configure LOCALBENCH_CLI and a temporary LOCALBENCH_HOME.")
        }
        let cli = CLI()
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        let insights = try await cli.query(Insights.self, at: executable, args: ["insights", "--language", "en"])
        XCTAssertTrue(insights.families.contains("M1"))
        var draft = LabDraft()
        draft.suites = [.performance]
        draft.repeats = 1
        draft.models = ["demo:a"]
        draft.experiments.contexts = "2048,4096"
        draft.experiments.kvTypes = ["q8_0", "f16"]
        draft.experiments.draft = "demo:small"
        var events = [Event]()
        try await cli.invoke(executable, args: draft.arguments) { events.append($0) }
        let run = try XCTUnwrap(events.last?.run)
        let report = try await cli.query(LabReport.self, at: executable,
            args: ["lab-show", run, "--out", dir.path, "--language", "en"])
        XCTAssertEqual(report.rows.count, 8)
        XCTAssertEqual(report.settings?.kvTypes, "f16,q8_0")
        XCTAssertEqual(report.settings?.speculative, true)
        XCTAssertEqual(report.curves?.contains { $0.kind == "context" }, true)
        XCTAssertNotNil(report.rows.first?.samples?.first?.calls?.first?.promptTokens)
        XCTAssertTrue(FileManager.default.fileExists(atPath: try XCTUnwrap(report.csv)))
        XCTAssertTrue(report.communityRows.isEmpty)
    }
}
