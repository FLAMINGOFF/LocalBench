import BenchCore
import XCTest

final class LabChartTests: XCTestCase {
    private func report(secondContext: Int = 2048, secondOutput: Int = 64) throws -> LabReport {
        let body = """
        {"run":"a","created":"2026-01-01","backend":"demo","status":"complete","synthetic":true,
         "curves":[{"model":"A","kind":"context","suite":"performance","metric":"generation_tps",
                    "points":[{"label":"8192","x":8192,"y":null}]}],
         "rows":[
          {"model":"A","suite":"performance","status":"complete","workload":"m",
           "samples":[{"calls":[{"prompt_tokens":512,"completion_tokens":64}]}],
           "variant":{"context":2048,"concurrency":1},"errors":0,"judged":0,"passed":0,"count":2,
           "telemetry":{"samples":[{"memory_used_bytes":2147483648,"cpu_pct":51,"gpu_pct":null}]},
           "metrics":{"generation_tps":{"n":2,"mean":40},"ttft_s":{"n":2,"mean":1},
           "total_s":{"n":2,"mean":8},"power_w":{"mean":20,"n":1}}},
          {"model":"B","suite":"performance","status":"complete","workload":"m",
           "samples":[{"calls":[{"prompt_tokens":512,"completion_tokens":\(secondOutput)}]}],
           "variant":{"context":\(secondContext),"concurrency":1},"errors":0,"judged":0,"passed":0,"count":2,
           "metrics":{"generation_tps":{"n":2,"mean":20},"ttft_s":{"n":2,"mean":2},"total_s":{"n":2,"mean":4}}},
          {"model":"A","suite":"math","status":"complete","errors":0,"judged":8,"passed":6,"count":8,
           "metrics":{"accuracy":{"mean":0.75,"n":1}}},
          {"model":"A","suite":"logic","status":"complete","errors":0,"judged":8,"passed":5,
           "count":9,"unverified":1,"metrics":{}}]}
        """
        return try decode(LabReport.self, from: Data(body.utf8))
    }

    func testRadarAvoidsUnmatchedAndMissingData() throws {
        let r = try report()
        XCTAssertEqual(r.chartModels, ["A", "B"])
        let radar = LabRadar(report: r, models: r.chartModels)
        XCTAssertEqual(radar.profiles, [[1, 1, 0.5], [0.5, 0.5, 1]])
        let tokens = try report(secondOutput: 63)
        XCTAssertTrue(LabRadar(report: tokens, models: tokens.chartModels).axes.isEmpty)
        let mismatch = try report(secondContext: 4096)
        XCTAssertTrue(LabRadar(report: mismatch, models: mismatch.chartModels).axes.isEmpty)
    }

    func testTelemetryAndCardPreserveUnknowns() throws {
        let r = try report()
        let sample = try XCTUnwrap(r.rows.first?.telemetry?.samples?.first)
        XCTAssertEqual(LabSignal.memory.value(sample), 2)
        XCTAssertEqual(LabSignal.cpu.value(sample), 51)
        XCTAssertNil(LabSignal.gpu.value(sample))
        XCTAssertNil(r.curves?.first?.points.first?.y)
        let card = LabCardData(report: r, model: "A")
        XCTAssertEqual(card.passed, 6)
        XCTAssertEqual(card.judged, 8)
        XCTAssertEqual(card.power, 20)
        XCTAssertEqual(card.speed, 40)
        XCTAssertNil(LabCardData(report: r, model: "B").power)
    }
}
