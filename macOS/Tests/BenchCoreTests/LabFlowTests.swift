import BenchCore
import Foundation
import XCTest

final class LabFlowTests: XCTestCase {
    func testPreviewMatchesRunAndSupportsLegacyPresets() throws {
        let legacy = try JSONEncoder().encode(LabDraft())
        XCTAssertFalse(String(decoding: legacy, as: UTF8.self).contains("storedTuning"))
        var draft = try JSONDecoder().decode(LabDraft.self, from: legacy)
        XCTAssertEqual(draft.tuning, LabTuning())
        draft.tuning.temperature = 0.5
        draft.tuning.topK = 48
        draft.tuning.topP = 0.85
        draft.tuning.taskLanguage = "zh"
        draft.tuning.difficulty = "easy"
        draft.tuning.think = true
        draft.tuning.preview = true
        draft.tuning.batches = "1, 4"
        XCTAssertNil(draft.issue)
        let arguments = draft.arguments.joined(separator: " ")
        for value in ["--batches 1,4", "--think", "--preview", "--temperature 0.5", "--top-p 0.85",
                      "--top-k 48", "--task-language zh", "--difficulty easy"] {
            XCTAssertTrue(arguments.contains(value), value)
        }
        XCTAssertEqual(draft.previewArguments.first, "lab-preview")
        XCTAssertEqual(Array(draft.previewArguments.dropFirst()), Array(draft.arguments.dropFirst()))
        let copy = try JSONDecoder().decode(LabDraft.self, from: JSONEncoder().encode(draft))
        XCTAssertEqual(copy, draft)
    }

    func testLocalJudgeAndBatchLimits() {
        var draft = LabDraft()
        draft.tuning.judge = true
        draft.tuning.judgeModel = "local judge"
        draft.tuning.judgeURL = "http://127.0.0.1:8888/v1"
        XCTAssertNil(draft.issue)
        XCTAssertTrue(draft.arguments.contains("local judge"))
        draft.tuning.judgeURL = "https://remote.invalid"
        XCTAssertNotNil(draft.issue)
        draft.tuning.judge = false
        XCTAssertFalse(draft.arguments.contains("--judge-url"))
        draft.tuning.topP = 0
        XCTAssertNotNil(draft.issue)
        draft.tuning.topP = 1
        for sizes in ["1,1", "0", "8,", "17", "off"] {
            draft.tuning.batches = sizes
            XCTAssertNotNil(draft.issue, sizes)
        }
        draft.tuning.batches = "1,8"
        draft.suites = [.math]
        XCTAssertNotNil(draft.issue)
        draft.suites = [.prefill]
        XCTAssertNil(draft.issue)
    }

    func testResidencyAndQueueOrder() {
        var draft = LabDraft()
        draft.suites = [.resident]
        XCTAssertNil(draft.issue)
        draft.models = ["a", "b", "c"]
        draft.move("c", before: "a")
        XCTAssertEqual(draft.models, ["c", "a", "b"])
        draft.move("c", before: "b")
        XCTAssertEqual(draft.models, ["a", "c", "b"])
        draft.move("unknown", before: "a")
        XCTAssertEqual(draft.models, ["a", "c", "b"])
        draft.sweep = true
        XCTAssertNotNil(draft.issue)
        draft.choose(.mlx)
        XCTAssertFalse(draft.suites.contains(.resident))
        XCTAssertFalse(LabBackend.mlx.supports(.mixed))
        XCTAssertFalse(LabBackend.gguf.supports(.chart))
        XCTAssertTrue(LabBackend.lmstudio.supports(.video))
    }

    func testRetryUsesOriginalIndices() throws {
        let bytes = Data("""
        {"run":"example","created":"now","synthetic":true,"status":"partial","backend":"demo",
         "rows":[{"suite":"math","model":"demo:a","status":"complete","count":1,"errors":0,
                  "metrics":{},"passed":1,"judged":1},
                 {"suite":"logic","model":"demo:a","status":"failed","count":0,"errors":1,
                  "metrics":{},"passed":0,"judged":0}]}
        """.utf8)
        let report = try decode(LabReport.self, from: bytes)
        XCTAssertNil(report.retryArguments(rows: []))
        XCTAssertNil(report.retryArguments(rows: [0]))
        XCTAssertNil(report.retryArguments(rows: [2]))
        XCTAssertEqual(report.retryArguments(rows: [1]), ["lab-resume", "example", "--retry-rows", "1"])
    }

    @MainActor
    func testHistoryAndPlanningThroughCLI() async throws {
        let env = ProcessInfo.processInfo.environment
        guard let executable = env["LOCALBENCH_CLI"], env["LOCALBENCH_HOME"] != nil else {
            throw XCTSkip("Configure LOCALBENCH_CLI and a temporary LOCALBENCH_HOME.")
        }
        var draft = LabDraft()
        draft.suites = [.prefill, .decode, .mixed, .resident, .bilingual, .contamination, .consistency,
                        .engineering, .document, .table, .chart, .rag, .audio, .video]
        draft.experiments.limit = 1
        draft.repeats = 1
        draft.warmup = 0
        let cli = CLI()
        let details = try await cli.query(LabModelInfo.self, at: executable, args: draft.modelDetails(for: "demo:a"))
        XCTAssertEqual(details.backend, "demo")
        let plan = try await cli.query(LabPlan.self, at: executable, args: draft.previewArguments)
        XCTAssertEqual(plan.models, 2)
        XCTAssertEqual(plan.rounds, plan.rows)
        var ids = [String]()
        for _ in 1...2 {
            var events = [Event]()
            try await cli.invoke(executable, args: draft.arguments) { events.append($0) }
            let run = try XCTUnwrap(events.last?.run)
            let report = try await cli.query(LabReport.self, at: executable, args: ["lab-show", run])
            XCTAssertEqual(plan.rows, report.rows.count)
            XCTAssertFalse(report.rows.compactMap { $0.ttftS?.p99 }.isEmpty)
            XCTAssertTrue(events.contains { $0.caseIndex == 1 && $0.caseTotal == 1 })
            ids.append(run)
        }
        let comparison = try await cli.query(LabReport.self, at: executable, args: ["lab-compare"] + ids)
        XCTAssertEqual(comparison.rows.count, 2 * plan.rows)
        for action in [LabHistoryAction.archive, .restore, .delete] {
            let result = try await cli.query(LabHistoryChange.self, at: executable, args: action.arguments(ids))
            XCTAssertEqual(result.affected, 2)
            let history = try await cli.query([LabHistory].self, at: executable, args: ["lab-history", "--all"])
            let rows = history.filter { ids.contains($0.run) }
            if action == .delete { XCTAssertTrue(rows.isEmpty) }
            else { XCTAssertEqual(rows.filter { $0.archived == (action == .archive) }.count, 2) }
        }
    }
}
