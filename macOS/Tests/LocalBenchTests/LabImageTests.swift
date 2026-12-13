import AppKit
import BenchCore
import XCTest
@testable import LocalBench

final class LabImageTests: XCTestCase {
    /// Exercise the same 2× render and PNG encoding path used by copy and save.
    func testShareCardRendersAtFullResolution() async throws {
        try await MainActor.run {
            let json = """
            {"run":"test","created":"2026-01-01","backend":"demo","status":"complete","synthetic":true,
             "device":{"chip":"Test chip","physical":17179869184},
             "rows":[{"model":"测试模型","suite":"performance","status":"complete","count":3,"errors":0,
               "passed":0,"judged":0,"metrics":{"generation_tps":{"n":3,"mean":46.7},
               "ttft_s":{"n":3,"mean":0.35},"power_w":{"n":1,"mean":11.3}}}]}
            """
            let report = try decode(LabReport.self, from: Data(json.utf8))
            let card = ShareCard(report: report, model: "测试模型", imported: false)
            let png = try labPNG(card)
            let image = try XCTUnwrap(NSBitmapImageRep(data: png))
            XCTAssertEqual(image.pixelsWide, 2000)
            XCTAssertEqual(image.pixelsHigh, 1120)
            XCTAssertGreaterThan(png.count, 10_000)
        }
    }
}
