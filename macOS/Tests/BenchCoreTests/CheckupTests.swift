import BenchCore
import Foundation
import XCTest

final class CheckupTests: XCTestCase {
    func testMissingCheckupEvidenceStaysOptional() throws {
        let json = """
        {"run":"test","status":"no_models","created":"today","chip":"test","fingerprint":"abc",
        "overall":null,"grade":null,"identity":{},"contexts":[],"models":[],"telemetry":{},
        "scores":[{"axis":"efficiency","weight":15,"value":null}],"regressions":[],
        "missing":["efficiency"],"bottlenecks":["no_models"]}
        """
        let report = try decode(CheckupReport.self, from: Data(json.utf8))
        XCTAssertNil(report.overall)
        XCTAssertNil(report.scores.first?.value)
        XCTAssertNil(report.largestModel)
        XCTAssertEqual(report.bottlenecks, ["no_models"])
    }

    func testUpgradeMeasurement() throws {
        let json = """
        {"id":"x","model":"test","backend":"gguf","quantization":"Q4","source":"local",
        "from_chip":"M1","to_chip":"M2","from_memory_gib":16,"to_memory_gib":24,
        "memory_gib_delta":8,"from_count":1,"to_count":2,"context":8192,"from_tps":10,
        "to_tps":20,"speed_pct":100,"efficiency_pct":null,"cost_per_tps":5.5}
        """
        let upgrade = try decode(Insights.Upgrade.self, from: Data(json.utf8))
        XCTAssertEqual(upgrade.memoryGibDelta, 8)
        XCTAssertEqual(upgrade.costPerTps, 5.5)
        XCTAssertNil(upgrade.efficiencyPct)
    }
}
