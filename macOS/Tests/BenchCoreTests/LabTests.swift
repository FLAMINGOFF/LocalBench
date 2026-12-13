import BenchCore
import XCTest

final class LabTests: XCTestCase {
    func testConversationSweepAndPowerPair() {
        var draft = LabDraft()
        draft.choose(.gguf)
        draft.add("/tmp/one.gguf")
        draft.suites = [.stress, .conversation]
        draft.advanced.autoConcurrency = true
        draft.advanced.powerSource = "battery"
        draft.advanced.powerPair = "saved"
        XCTAssertNil(draft.issue)
        XCTAssertTrue(draft.arguments.contains("--auto-concurrency"))
        XCTAssertTrue(draft.arguments.contains("conversation"))
        XCTAssertTrue(draft.arguments.contains("--power-pair"))
        draft.experiments.concurrencies = "1,2"
        XCTAssertNotNil(draft.issue)
        draft.choose(.mlx)
        XCTAssertFalse(draft.suites.contains(.conversation))
        XCTAssertFalse(draft.arguments.contains("--power-pair"))
    }

    func testLocalServiceAndQueueArguments() {
        var draft = LabDraft()
        draft.choose(.lmstudio)
        XCTAssertEqual(draft.discovery, ["lab-models", "--backend", "lmstudio", "--url",
                                         "http://127.0.0.1:1234/v1"])
        XCTAssertNotNil(draft.issue)
        draft.add("local 4-bit")
        draft.add("local 8-bit")
        draft.add(" local 4-bit ")
        draft.suites = [.performance, .stress, .custom]
        XCTAssertNotNil(draft.issue)
        draft.dataset = "/tmp/local dataset.jsonl"
        draft.sweep = true
        XCTAssertNil(draft.issue)
        XCTAssertEqual(draft.models, ["local 4-bit", "local 8-bit"])
        XCTAssertTrue(draft.arguments.contains("--quant-sweep"))
        XCTAssertTrue(draft.arguments.contains(draft.dataset))
        XCTAssertTrue(draft.arguments.joined(separator: " ").contains("--concurrency 4"))
        draft.suites = [.performance]
        XCTAssertFalse(draft.arguments.contains("--dataset"))
        XCTAssertTrue(draft.arguments.joined(separator: " ").contains("--concurrency 1"))
        for bad in ["https://external.invalid", "http://user@localhost", "http://127.0.0.1/?key=x"] {
            draft.endpoint = bad
            XCTAssertNotNil(draft.endpointError)
        }
        draft.endpoint = "https://[::1]:8000/v1"
        XCTAssertNil(draft.endpointError)
    }

    func testBackendSwitchAndBounds() {
        var draft = LabDraft()
        XCTAssertNil(draft.issue)
        draft.suites = Set(LabSuite.allCases)
        draft.choose(.mlx)
        XCTAssertFalse(draft.suites.contains(.vision))
        XCTAssertFalse(draft.suites.contains(.stress))
        XCTAssertFalse(draft.suites.contains(.agent))
        XCTAssertTrue(draft.models.isEmpty)
        draft.choose(.gguf)
        draft.suites = [.stress]
        draft.add("/Users/example/My Model.gguf")
        XCTAssertTrue(draft.arguments.contains("/Users/example/My Model.gguf"))
        XCTAssertFalse(draft.arguments.contains("--url"))
        XCTAssertNil(draft.issue)
        draft.concurrency = 17
        XCTAssertNotNil(draft.issue)
        draft.concurrency = 1
        draft.context = 1024
        draft.inputTokens = 1024
        XCTAssertNotNil(draft.issue)
        draft.inputTokens = 1
        draft.repeats = 0
        XCTAssertNotNil(draft.issue)
    }

    func testIntervalAndProgressDecoding() throws {
        let bytes = Data("""
        {"model":"one","suite":"performance","status":"complete",
         "count":3,"passed":0,"judged":0,"errors":0,
         "samples":[{"calls":[{"generation_tps":2.5,"generation_source":"estimated"}]}],
         "metrics":{"ttft_s":{"n":3,"mean":0.4,"low":0.2,"high":0.7}},
         "comparison":{"baseline":"base","identical_workload":true,
            "metrics":{"ttft_s":{"difference":0.3,"percent":300}}}}
        """.utf8)
        let row = try decode(LabRow.self, from: bytes)
        XCTAssertEqual(row.metrics["ttft_s"]?.high, 0.7)
        XCTAssertEqual(row.generationSources, ["estimated"])
        XCTAssertEqual(row.comparison?.metrics["ttft_s"]?.difference, 0.3)
        let event = try decode(Event.self, from: Data("""
            {"event":"lab_progress","run":"demo","model":"demo:a","suite":"performance","completed":1}
            """.utf8))
        XCTAssertEqual(event.model, "demo:a")
        XCTAssertEqual(event.suite, "performance")
    }

    @MainActor
    func testLabReplayThroughCLI() async throws {
        let env = ProcessInfo.processInfo.environment
        guard let executable = env["LOCALBENCH_CLI"], env["LOCALBENCH_HOME"] != nil else {
            throw XCTSkip("Configure LOCALBENCH_CLI and a temporary LOCALBENCH_HOME.")
        }
        let cli = CLI()
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        let dataset = dir.appendingPathComponent("example questions.jsonl")
        try #"{"id":"one","prompt":"2+2?","expected":"4","rubric":"exact"}"#
            .write(to: dataset, atomically: true, encoding: .utf8)
        var draft = LabDraft()
        draft.models = ["demo:a"]
        draft.sweep = true
        draft.suites = [.performance, .custom, .stress]
        draft.dataset = dataset.path
        let available = try await cli.query([String].self, at: executable, args: draft.discovery)
        XCTAssertTrue(available.contains("demo:a"))
        var events: [Event] = []
        try await cli.invoke(executable, args: draft.arguments) { events.append($0) }
        XCTAssertTrue(events.contains { $0.event == "lab_progress" })
        let id = try XCTUnwrap(events.last?.run)
        let history = try await cli.query([LabHistory].self, at: executable, args: ["lab-history"])
        XCTAssertTrue(history.contains { $0.id == id && $0.synthetic })
        let report = try await cli.query(LabReport.self, at: executable,
                                         args: ["lab-show", id, "--out", dir.path])
        XCTAssertTrue(report.synthetic)
        XCTAssertEqual(report.rows.count, 6)
        let perf = try XCTUnwrap(report.rows.first { $0.suite == "performance" })
        XCTAssertEqual(perf.metrics["ttft_s"]?.n, 3)
        XCTAssertNotNil(perf.metrics["ttft_s"]?.low)
        XCTAssertEqual(perf.generationSources, ["synthetic"])
        XCTAssertNotNil(report.rows.first { $0.suite == "stress" }?.latencyS?.p95)
        let path = try XCTUnwrap(report.json)
        let reopened = try LabReport.read(URL(fileURLWithPath: path))
        XCTAssertEqual(reopened.run, id)
        XCTAssertTrue(FileManager.default.fileExists(atPath: try XCTUnwrap(report.html)))
    }
}
