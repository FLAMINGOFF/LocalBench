import XCTest
import BenchCore

final class ProtocolTests: XCTestCase {
    private let file = URL(fileURLWithPath: "/tmp/my plan.json")

    func testDraftArgumentsAreIndependentOfShell() {
        var draft = Draft.demo
        draft.a = "/Users/me/MLX models/A & B"
        draft.contexts = [32768, 8192]
        draft.seed = "10"
        XCTAssertTrue(draft.valid)
        let args = draft.planArguments(file: file)
        XCTAssertEqual(args[2], draft.a)
        XCTAssertTrue(args.contains(file.path))
        XCTAssertTrue(args.contains("8192,32768"))
        XCTAssertFalse(args.contains("--retain-raw"))
        XCTAssertFalse(args.contains("--python"))
        draft.contexts = [8192]
        XCTAssertFalse(draft.valid)
        draft.soakAt = 0
        XCTAssertTrue(draft.valid)
        draft.preset = .quick
        draft.compare = false
        draft.python = true
        let quick = draft.planArguments(file: file)
        XCTAssertFalse(quick.contains("--b"))
        XCTAssertFalse(quick.contains("--contexts"))
        XCTAssertFalse(quick.contains("--python"))
        draft.seed = "2147483648"
        XCTAssertFalse(draft.valid)
    }

    func testNightWindowPreservesRepeatedHour() throws {
        var window = NightWindow()
        window.zone = "Australia/Melbourne"
        let parser = ISO8601DateFormatter()
        window.start = try XCTUnwrap(parser.date(from: "2026-04-05T02:30:00+11:00"))
        window.end = try XCTUnwrap(parser.date(from: "2026-04-05T02:30:00+10:00"))
        let args = window.arguments(file: file)
        XCTAssertTrue(args.contains("2026-04-05T02:30:00+11:00"))
        XCTAssertTrue(args.contains("2026-04-05T02:30:00+10:00"))
    }

    func testRiskAndMissingTimeArePreserved() throws {
        func preview(_ level: String, allowed: Bool = false) throws -> PlanPreview {
            let json = """
            {"configs":{"A":{"name":"a"}},"preflight":{"A":{
            "8192":{"level":"\(level)","calibration_allowed":\(allowed),
            "margin":-12345678,"reasons":["risk"]}}},
            "workload":{"requests":7,"long_tokens":0,"upper_seconds":null},"seed":7}
            """
            return try decode(PlanPreview.self, from: Data(json.utf8))
        }
        let high = try preview("high", allowed: true)
        XCTAssertNil(high.workload.upperSeconds)
        XCTAssertEqual(high.rows.first?.risk.margin, -12345678)
        XCTAssertTrue(high.canCalibrate)
        XCTAssertFalse(high.safeToSchedule)
        XCTAssertFalse(try preview("high").canCalibrate)
        XCTAssertFalse(try preview("blocked", allowed: true).canCalibrate)
        XCTAssertFalse(try preview("near").safeToSchedule)
        XCTAssertTrue(try preview("ok").safeToSchedule)
    }

    func testEventProjectionAllowsMissingCounters() throws {
        let json = """
        {"event":"prefill","run":"r01","input_tokens":8191,"case":"short-03","remaining_seconds":2.5}
        """
        let event = try decode(Event.self, from: Data(json.utf8))
        XCTAssertEqual(event.case, "short-03")
        XCTAssertEqual(event.inputTokens, 8191)
        XCTAssertEqual(event.remainingSeconds, 2.5)
        XCTAssertNil(event.available)
    }

    @MainActor
    func testInstalledCLI() async throws {
        let env = ProcessInfo.processInfo.environment
        guard let executable = env["LOCALBENCH_CLI"], env["LOCALBENCH_HOME"] != nil else {
            throw XCTSkip("Set LOCALBENCH_CLI and a temporary LOCALBENCH_HOME for a real CLI replay.")
        }
        let cli = CLI()
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let plan = folder.appendingPathComponent("demo plan.json")
        let request = Draft.demo.planArguments(file: plan)
        let preview = try await cli.query(PlanPreview.self, at: executable, args: request)
        XCTAssertEqual(preview.workload.requests, 126)
        XCTAssertTrue(preview.safeToSchedule)
        var events: [Event] = []
        try await cli.invoke(executable, args: ["run", plan.path]) { events.append($0) }
        XCTAssertEqual(events.last?.event, "session_end")
        let run = try XCTUnwrap(events.last?.run)
        let history = try await cli.query([HistoryItem].self, at: executable, args: ["history"])
        XCTAssertTrue(history.contains { $0.id == run })
        let paths = try await cli.query(ReportFiles.self, at: executable,
                                        args: ["report", run, "--out", folder.path])
        let json = try Data(contentsOf: URL(fileURLWithPath: paths.json))
        let report = try decode(Report.self, from: json)
        XCTAssertTrue(report.synthetic)
        XCTAssertEqual(report.configs["A"]?.zh.passed, 18)
        XCTAssertEqual(report.configs["A"]?.zh.planned, 20)
        XCTAssertEqual(report.configs["A"]?.short.ttftS, 0.8)
        XCTAssertEqual(report.configs["A"]?.soak.status, "pass")
        XCTAssertEqual(report.configs["A"]?.soak.passed, 44)
        XCTAssertEqual(report.configs["A"]?.soak.judged, 45)
        XCTAssertEqual(report.paired("short").count, 5)
    }
}
