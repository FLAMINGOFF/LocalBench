import Foundation
import XCTest
import BenchCore

final class AdvisorTests: XCTestCase {
    func testSweepKeepsOnlyModelSelection() throws {
        var source = LabDraft()
        source.choose(.gguf)
        source.models = ["/tmp/test.gguf"]
        source.tuning.preview = true
        source.tuning.judge = true
        source.dataset = "/tmp/private.jsonl"
        let plan = try XCTUnwrap(AdvisorNeed.coding.sweep(using: source, cache: true))
        XCTAssertNil(plan.issue)
        XCTAssertEqual(plan.models, source.models)
        XCTAssertEqual(plan.suites, [.performance, .code, .stress])
        XCTAssertTrue(plan.arguments.contains("--batches"))
        XCTAssertTrue(plan.arguments.contains("--kv-types"))
        XCTAssertFalse(plan.tuning.preview)
        XCTAssertFalse(plan.tuning.judge)
        XCTAssertTrue(plan.dataset.isEmpty)
        XCTAssertNil(AdvisorNeed.vision.sweep(using: source))
        source.choose(.mlx)
        source.models = ["/tmp/test"]
        let serial = try XCTUnwrap(AdvisorNeed.chat.sweep(using: source))
        XCTAssertFalse(serial.suites.contains(.stress))
        XCTAssertTrue(serial.tuning.batches.isEmpty)
        XCTAssertNil(AdvisorNeed.agent.sweep(using: source))
    }

    func testMissingEnergyEvidenceRemainsNil() throws {
        let data = """
        {"runs":[],"need":"coding","skipped":0,"synthetic":false,"caveat":"paired",
         "choices":[],"models":[],"timeline":[],"tradeoffs":[],
         "costs":{"api":{"per_million":5,"daily":0.5,"monthly":15.21,"annual":182.5},
                  "local":null,"feasible":false,"break_even_days":null}}
        """
        let report = try decode(AdvisorReport.self, from: Data(data.utf8))
        XCTAssertNil(report.costs.local)
        XCTAssertNil(report.costs.breakEvenDays)
        XCTAssertEqual(report.costs.api.perMillion, 5)
    }
}
