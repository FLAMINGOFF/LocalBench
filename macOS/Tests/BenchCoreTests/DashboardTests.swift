import BenchCore
import Foundation
import XCTest

final class DashboardTests: XCTestCase {
    func testQuickScoreUsesNamedSubscoreAndNoInventedComposite() throws {
        let result = """
        {"run":"abc","status":"completed","created":"2026","chip":"Fixture","mode":"quick","hardware_only":true,
         "fingerprint":"f","identity":{},"scores":[],"regressions":[],"telemetry":{},"models":[],"contexts":[],
         "bottlenecks":[],"missing":[],"hardware":{"status":"completed","measured":{},"overall":null,"issues":[],
         "scores":[{"axis":"cpu","weight":20,"value":null},{"axis":"gpu","weight":25,"value":73.55}]}}
        """
        func parse(_ json: String) throws -> DashboardScore? {
            DashboardScore(try decode(CheckupReport.self, from: Data(json.utf8)))
        }
        let metric = try XCTUnwrap(parse(result))
        XCTAssertEqual(metric.kind, .component("gpu"))
        XCTAssertEqual(metric.value, 73.55)
        XCTAssertNil(try parse(result.replacingOccurrences(of: "73.55", with: "null")))
        XCTAssertNil(try parse(result.replacingOccurrences(of: "completed", with: "blocked")))
        XCTAssertNil(try parse(result.replacingOccurrences(of: "73.55", with: "119")))
        let full = result.replacingOccurrences(of: #""overall":null"#, with: #""overall":82.2"#)
        XCTAssertEqual(try parse(full)?.kind, .hardware)
    }

    func testCPUAndMissingReadings() throws {
        let first = ProcessorTicks(work: 200, idle: 1000)
        let next = ProcessorTicks(work: 246, idle: 1154)
        XCTAssertEqual(try XCTUnwrap(next.utilization(since: first)), 23, accuracy: 0.0001)
        XCTAssertNil(first.utilization(since: next))
        XCTAssertNil(first.utilization(since: nil))
        XCTAssertNil(first.utilization(since: first))
        let point = DashboardReading(cpu: 0, gpu: .nan, memory: 101)
        XCTAssertEqual(point.cpu, 0)
        XCTAssertNil(point.gpu)
        XCTAssertNil(point.memory)
    }

    func testCertificateLinksOnlyAdmitExactDigest() throws {
        let id = String(repeating: "9f", count: 32)
        let valid = "localbench://certificate/" + id
        let site = "https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site/#verify=" + id
        for link in [valid, site] {
            XCTAssertEqual(LocalCertificate.identifier(in: try XCTUnwrap(URL(string: link))), id)
        }
        for link in [valid + "?file=x", valid + "/../x", valid + "0", valid.uppercased(),
                     "https://example.org/#verify=" + id, "localbench://certificate/invalid"] {
            XCTAssertNil(LocalCertificate.identifier(in: try XCTUnwrap(URL(string: link))))
        }
    }

    func testCheckupHistoryDecodesOptionalScores() throws {
        let rows = """
        [{"run":"r","chip":"Fixture","status":"completed","created":"2026","mode":"quick",
          "hardware_score":null,"model_score":null,"overall":null}]
        """
        let entries = try decode([DashboardRecord].self, from: Data(rows.utf8))
        XCTAssertEqual(entries.first?.mode, "quick")
        XCTAssertNil(entries.first?.hardwareScore)
        XCTAssertNil(entries.first?.grade)
    }
}
