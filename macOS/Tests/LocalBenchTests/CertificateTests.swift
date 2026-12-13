import AppKit
import BenchCore
import XCTest
@testable import LocalBench

final class CertificateTests: XCTestCase {
    @MainActor
    func testCertificateQRAndFileRendering() async throws {
        let id = String(repeating: "a1", count: 32)
        let json = """
        {"id":"\(id)","run":"fixture","chip":"Test fixture","physical":34359738368,"status":"complete",
         "created":"2026-01-01T12:00:00Z","source":"user_submitted","cohort":"test","valid":true,
         "verification_url":"https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site/#verify=\(id)",
         "grade":"A","score":82.3,"sample_count":0,"issues":[],"mode":"standard"}
        """
        let record = try decode(LocalCertificate.self, from: Data(json.utf8))
        XCTAssertTrue(record.canShare)
        XCTAssertNil(record.localJSON)
        let local = json.replacingOccurrences(of: "user_submitted", with: "local")
            .replacingOccurrences(of: "\"cohort\":", with: "\"json\":\"/tmp/\(id).json\",\"cohort\":")
        let saved = try decode(LocalCertificate.self, from: Data(local.utf8))
        XCTAssertEqual(saved.localJSON?.lastPathComponent, id + ".json")
        let otherFile = local.replacingOccurrences(of: "/tmp/", with: "/tmp/../")
        XCTAssertNil(try decode(LocalCertificate.self, from: Data(otherFile.utf8)).localJSON)
        XCTAssertNotNil(CertificateCard.qr(record))
        let card = CertificateCard(data: record)
        let image = try XCTUnwrap(NSBitmapImageRep(data: labPNG(card)))
        XCTAssertEqual(image.pixelsWide, 1412)
        XCTAssertGreaterThan(try card.pdf().count, 1000)
        let other = json.replacingOccurrences(of: "site/#verify=", with: "site/#unexpected=")
        let invalid = try decode(LocalCertificate.self, from: Data(other.utf8))
        XCTAssertFalse(invalid.canShare)
        XCTAssertNil(CertificateCard.qr(invalid))
    }
}
