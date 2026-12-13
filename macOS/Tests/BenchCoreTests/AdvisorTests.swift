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

extension AdvisorTests {
    func testRecommendationAddressesOnlyPersistedRunAndRow() throws {
        let data = """
        {"id":"run-a-3","run":"run-a","row":3,"goal":"quality","model":"private",
         "backend":"gguf","suite":"logic","quantization":"Q4","context":4096,
         "width":1,"score":0.9,"candidates":2,"support":3}
        """
        let item = try decode(TuningOption.self, from: Data(data.utf8))
        XCTAssertEqual(item.retestArguments, ["retest", "run-a", "--row", "3", "--goal", "quality"])
        XCTAssertEqual(item.parameters("mlx"), ["parameters", "run-a", "--row", "3", "--runtime", "mlx"])
        XCTAssertNil(item.p95S)
    }

    func testProjectedCapacityHasNoInferredMeasurements() throws {
        let data = """
        {"projection":{"context":8192,"bits":4,"size":32,"weights_gib":15,"cache_gib":2,
        "margin_gib":17,"future_margin_gib":12,"reserve_gib":12,"workspace_gib":2,
        "growth_pct":25,"required_gib":19,"slots":1,"layers":64,"memory":48,
        "runtime":"mlx","kv":"f16","color":"green","context_ceiling":77824},
        "caveat":"projected"}
        """
        let scenario = try decode(CapacityScenario.self, from: Data(data.utf8))
        XCTAssertEqual(scenario.projection.marginGib, 17)
        XCTAssertNil(scenario.observed)
        XCTAssertNil(scenario.comparisons)
    }
}
