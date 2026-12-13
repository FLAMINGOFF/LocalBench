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

    func testPrivateReplayResetsJudgesAndSizingButKeepsModelSelection() throws {
        var selection = LabDraft()
        selection.choose(.openai)
        selection.endpoint = "http://127.0.0.1:8461/v1"
        selection.add("local")
        var prior = try XCTUnwrap(AdvisorNeed.chat.sweep(using: selection))
        XCTAssertFalse(prior.tuning.batches.isEmpty)
        prior.tuning.preview = true
        prior.tuning.judge = true
        prior.tuning.judgeModel = "private judge"
        prior.advanced.judges = [LabPeer(backend: .openai, model: "other judge")]
        prior.advanced.inputSizes = "2048,4096"
        prior.advanced.passK = 2
        prior.experiments.autoRuntime = true
        prior.experiments.limit = 1
        let draft = prior.workloadReplay("/tmp/private data.jsonl")
        XCTAssertNil(draft.issue)
        XCTAssertEqual(draft.suites, [.custom])
        XCTAssertEqual(draft.repeats, 1)
        XCTAssertEqual(draft.backend, selection.backend)
        XCTAssertEqual(draft.endpoint, selection.endpoint)
        XCTAssertEqual(draft.models, selection.models)
        XCTAssertEqual(draft.tuning, LabTuning())
        XCTAssertEqual(draft.advanced, LabExtensions())
        XCTAssertEqual(draft.experiments, LabExperiments())
        XCTAssertTrue(draft.arguments.contains("/tmp/private data.jsonl"))
        XCTAssertFalse(draft.arguments.contains("--preview"))
        XCTAssertFalse(draft.arguments.contains("--judge-model"))
    }

    func testUnscoredHistoryAndSourceRoundTrip() throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".jsonl")
        defer { try? FileManager.default.removeItem(at: file) }
        let original = """
        {"id":"work-a","rubric":"unscored","source_type":"user_reviewed","history":[{"role":"user","content":"one"},{"role":"assistant","content":"two"}],"prompt":"next?"}
        """
        try Data(original.utf8).write(to: file)
        var draft = try XCTUnwrap(CaseDraft.load(file).first)
        XCTAssertEqual(draft.sourceType, "user_reviewed")
        XCTAssertEqual(draft.history.first?.user, "one")
        XCTAssertEqual(draft.history.first?.assistant, "two")
        XCTAssertTrue(draft.reference.isEmpty)
        let saved = try draft.record(1, attachments: [])
        let obj = try XCTUnwrap(JSONSerialization.jsonObject(with: saved) as? [String: Any])
        XCTAssertNil(obj["expected"])
        XCTAssertEqual(obj["rubric"] as? String, "unscored")
        draft.history[0].assistant = "edited\nreply"
        draft.sourceType = "authored"
        draft.rubric = "exact"
        draft.reference = "three"
        try draft.record(1, attachments: []).write(to: file)
        let copy = try XCTUnwrap(CaseDraft.load(file).first)
        XCTAssertEqual(copy.sourceType, "authored")
        XCTAssertEqual(copy.history.first?.assistant, "edited\nreply")
        XCTAssertEqual(copy.reference, "three")
    }

    func testUneditableRecordsRejectedWithoutDroppingUnknownData() throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".jsonl")
        defer { try? FileManager.default.removeItem(at: file) }
        let lines = [
            #"{"prompt":"q","expected":"a","unsupported":true}"#,
            #"{"prompt":"q","expected":"a","history":[{"role":"user","content":"one"}]}"#,
            #"{"prompt":"q","expected":"a","history":[{"role":"assistant","content":"one"},{"role":"user","content":"two"}]}"#,
            #"{"prompt":"q","expected":"a","source_type":"unknown"}"#,
            #"{"prompt":"q","expected":"a","rubric":"unscored"}"#
        ]
        for line in lines {
            try Data(line.utf8).write(to: file)
            XCTAssertThrowsError(try CaseDraft.load(file)) { error in
                XCTAssertTrue(error.localizedDescription.contains("#1"))
            }
        }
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
        var replay = CaseDraft()
        replay.rubric = "unscored"
        replay.prompt = "What did you just say?"
        replay.history = [ConversationTurn(user: "Hi", assistant: "Hello")]
        replay.sourceType = "imported"
        let file = try await CaseWorkbook.save([draft, replay], in: root, cli: CLI(), executable: cliPath)
        let loaded = try CaseDraft.load(file)
        XCTAssertEqual(loaded.first?.reference, "4")
        XCTAssertEqual(loaded.last?.history.first?.assistant, "Hello")
        XCTAssertEqual(loaded.last?.sourceType, "imported")
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: root.path).count, 1)
    }
}
