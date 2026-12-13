import BenchCore
import Foundation
import XCTest

final class AdvancedTests: XCTestCase {
    func testPrioritiesAndDragReorderAreStableAndPersisted() throws {
        var draft = LabDraft()
        draft.models = ["a", "b", "c"]
        draft.prioritize("c", value: 1)
        draft.prioritize("a", value: -1)
        XCTAssertEqual(draft.models, ["c", "b", "a"])
        draft.shift("b", by: -1)
        XCTAssertEqual(draft.models, ["b", "c", "a"])
        XCTAssertEqual(draft.priority("b"), 1)
        draft.move("a", before: "b")
        XCTAssertEqual(draft.orderedModels, ["a", "b", "c"])
        let copy = try JSONDecoder().decode(LabDraft.self, from: JSONEncoder().encode(draft))
        XCTAssertEqual(copy, draft)
        draft.removeModel("c")
        XCTAssertEqual(draft.priority("c"), 0)
        draft.choose(.mlx)
        XCTAssertTrue(draft.advanced.priorities.isEmpty)
    }

    func testSweepsOptionalPassAndJudgePeers() throws {
        var draft = LabDraft()
        XCTAssertFalse(draft.arguments.contains("--pass-k"))
        draft.advanced.inputSizes = "64, 128"
        draft.advanced.outputSizes = "16,32"
        draft.advanced.passK = 1
        draft.tuning.judge = true
        draft.tuning.judgeModel = "primary"
        draft.advanced.judges = [LabPeer(backend: .openai, model: "secondary")]
        XCTAssertNil(draft.issue)
        let command = draft.arguments.joined(separator: " ")
        for flag in ["--input-sizes 64,128", "--output-sizes 16,32", "--pass-k 1",
                     "--judge-peer secondary", "--judge-peer-url"] {
            XCTAssertTrue(command.contains(flag), flag)
        }
        XCTAssertEqual(Array(draft.arguments.dropFirst()), Array(draft.previewArguments.dropFirst()))
        draft.advanced.passK = draft.repeats + 1
        XCTAssertNotNil(draft.issue)
        draft.advanced.passK = 0
        draft.advanced.inputSizes = "64,64"
        XCTAssertNotNil(draft.issue)
        draft.advanced.inputSizes = ""
        draft.suites = [.prefix]
        XCTAssertNotNil(draft.issue)
        draft.advanced.outputSizes = ""
        XCTAssertNil(draft.issue)
        draft.advanced.judges = [LabPeer(backend: .openai, model: "remote", endpoint: "https://example.org")]
        XCTAssertNotNil(draft.issue)
    }

    func testJSONLRoundTripAndInvalidMedia() throws {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".jsonl")
        defer { try? FileManager.default.removeItem(at: url) }
        var record = CaseDraft()
        record.rubric = "json"
        record.prompt = "line 1\nline 2"
        record.reference = #"{"result":42}"#
        record.language = "en"
        record.pair = "pair-1"
        let data = try record.record(1, attachments: [])
        try data.write(to: url)
        let copy = try XCTUnwrap(CaseDraft.load(url).first)
        XCTAssertEqual(copy.key, "case-1")
        XCTAssertEqual(copy.prompt, record.prompt)
        XCTAssertEqual(copy.reference, record.reference)
        XCTAssertEqual(copy.pair, record.pair)
        try record.record(1, attachments: ["../image.png"]).write(to: url)
        XCTAssertThrowsError(try CaseDraft.load(url))
        record.rubric = "number"
        record.reference = "nan"
        XCTAssertThrowsError(try record.record(1, attachments: []))
        record.assets = [URL(fileURLWithPath: "/tmp/attachment.mov")]
        XCTAssertEqual(record.conversion(url)?.last, "4")
    }

    @MainActor
    func testEditorSavesSelfContainedDatasetWithCLIPreview() async throws {
        guard let cliPath = ProcessInfo.processInfo.environment["LOCALBENCH_CLI"] else {
            throw XCTSkip("Set LOCALBENCH_CLI to test Lab preview")
        }
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("Lab draft " + UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: root) }
        var draft = CaseDraft()
        draft.prompt = "2+2?"
        draft.reference = "4"
        let file = try await CaseWorkbook.save([draft], in: root, cli: CLI(), executable: cliPath)
        XCTAssertEqual(try CaseDraft.load(file).first?.reference, "4")
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: root.path).count, 1)
    }
}
