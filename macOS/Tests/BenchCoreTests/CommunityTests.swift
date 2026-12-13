import Foundation
import XCTest
import BenchCore

final class CommunityTests: XCTestCase {
    private var entry: [String: Any] {
        [
            "v": 1, "id": "0123456789abcdef", "version": "0.3.0", "model": "small+4",
            "chip": "Apple M4", "backend": "mlx", "memory_gib": 64, "context": 8192,
            "input_tokens": 512, "output_tokens": 128, "repeat": 3, "concurrency": 1, "warmup": 1,
            "generation_tps": 50.0, "ttft_s": 0.2, "total_s": 3.5, "throughput_tps": NSNull(),
            "cohort": "standard", "seed": 42, "suite": "performance", "status": "complete",
            "synthetic": false
        ]
    }

    private let json = URL(fileURLWithPath: "/tmp/Bench export.json")

    private func read<T: Decodable>(_ type: T.Type, _ dict: [String: Any]) throws -> T {
        try decode(type, from: JSONSerialization.data(withJSONObject: dict))
    }

    func testOnlyExplicitSyncRequestsNetwork() {
        XCTAssertEqual(CommunityRequest.local.arguments, ["community", "list"])
        XCTAssertEqual(CommunityRequest.load(json).arguments, ["community", "list", "--import", json.path])
        XCTAssertEqual(CommunityRequest.sync.arguments, ["community", "list", "--sync"])
    }

    func testRankingPreservesServerCohortsAndRanks() throws {
        var slow = entry
        slow["rank"] = 3
        slow["source"] = "github"
        slow["issue"] = 42
        var local = entry
        local["id"] = "other"
        local["model"] = "Medium"
        local["rank"] = 1
        local["source"] = "local"
        var different = slow
        different["id"] = "third"
        different["cohort"] = "large"
        different["context"] = 32768
        let board = try read(CommunityBoard.self, [
            "entries": [slow, different, local], "imported": 3, "rejected": 0,
            "synced": true, "caveat": "Self-reported"
        ])
        XCTAssertEqual(board.cohorts.count, 2)
        let rows = board.results(cohort: "standard", search: "APPLE")
        XCTAssertEqual(rows.map(\.rank), [1, 3])
        XCTAssertNil(rows.first?.issueURL)
        XCTAssertEqual(rows.last?.issueURL?.absoluteString, "https://github.com/FLAMINGOFF/LocalBench/issues/42")
        XCTAssertEqual(board.results(cohort: "standard", search: "small").first?.rank, 3)
        XCTAssertEqual(rows.first?.ttftS, 0.2)
        XCTAssertNil(rows.first?.throughputTps)
    }

    func testExportRequiresCompleteRealMeasurementsAndOriginalRowIndex() throws {
        let stat = ["n": 3, "mean": 1]
        let good: [String: Any] = [
            "model": "Small", "suite": "performance", "status": "complete",
            "count": 3, "passed": 0, "judged": 0, "errors": 0,
            "metrics": ["ttft_s": stat, "generation_tps": stat, "total_s": stat]
        ]
        var other = good, failed = good, incomplete = good
        other["suite"] = "math"
        failed["errors"] = 1
        incomplete["metrics"] = ["generation_tps": stat]
        var data: [String: Any] = [
            "run": "sample", "backend": "mlx", "created": "now", "status": "complete",
            "synthetic": false, "rows": [other, failed, good, incomplete]
        ]
        let report = try read(LabReport.self, data)
        XCTAssertEqual(report.communityRows, [2])
        XCTAssertEqual(report.communityExport(row: 2, to: json),
                       ["community", "export", "sample", "--row", "2", "--out", json.path])
        XCTAssertNil(report.communityExport(row: 0, to: json))
        let privateKey = URL(fileURLWithPath: "/tmp/key.pem")
        XCTAssertEqual(report.communityExport(row: 2, to: json, signingKey: privateKey),
                       ["community", "export", "sample", "--row", "2", "--out", json.path,
                        "--sign-key", privateKey.path])
        XCTAssertNil(report.communityExport(row: 2, to: json, signingKey: json))
        data["settings"] = ["repeat": 4]
        XCTAssertTrue(try read(LabReport.self, data).communityRows.isEmpty)
        data["settings"] = ["repeat": 3, "kv_types": "q8_0"]
        XCTAssertTrue(try read(LabReport.self, data).communityRows.isEmpty)
        data["settings"] = ["repeat": 3, "speculative": true]
        XCTAssertTrue(try read(LabReport.self, data).communityRows.isEmpty)
        data.removeValue(forKey: "settings")
        data["synthetic"] = true
        XCTAssertTrue(try read(LabReport.self, data).communityRows.isEmpty)
        data["synthetic"] = false
        data["status"] = "interrupted"
        XCTAssertTrue(try read(LabReport.self, data).communityRows.isEmpty)
    }

    func testOnlyReviewMatchingPublicIssueDraft() throws {
        func draft(_ payload: [String: Any], host: String = "github.com",
                   suffix: String = "", expected: [String: Any]? = nil) throws -> CommunityExport.Draft? {
            let data = try JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys])
            let v = payload["v"] as? Int ?? 1
            let body = "<!-- localbench-v\(v) -->\n```json\n" + String(decoding: data, as: UTF8.self) + "\n```"
            let escaped = try XCTUnwrap(body.addingPercentEncoding(withAllowedCharacters: .alphanumerics))
            let query = "title=%5BLocalBench+benchmark+v\(v)%5D+0123456789ab&body=" + escaped
            let url = "https://\(host)/FLAMINGOFF/LocalBench/issues/new?" + query + suffix
            return try read(CommunityExport.self, ["entry": expected ?? entry, "path": json.path, "url": url]).draft
        }
        var modern = entry
        modern["v"] = 2
        modern["sample_count"] = 3
        modern["actual_input_tokens"] = 511.5
        modern["actual_output_tokens"] = 124.0
        modern["generation_source"] = "native"
        modern["quantization"] = "Q4"
        modern["workload_digest"] = "workload"
        modern["length_digest"] = "lengths"
        XCTAssertNotNil(try draft(modern, expected: modern))
        var extraV2 = modern
        extraV2["private_path"] = "/Users/example"
        XCTAssertNil(try draft(extraV2, expected: modern))
        var signed = modern
        signed["v"] = 3
        for field in ["engine_digest", "model_digest", "evidence_digest"] {
            signed[field] = String(repeating: "a", count: 64)
        }
        signed["power_source"] = NSNull()
        signed["joules_per_token"] = NSNull()
        signed["signature"] = NSNull()
        XCTAssertNotNil(try draft(signed, expected: signed))
        var proof = ["key": Data(repeating: 1, count: 32).base64EncodedString(),
                     "sig": Data(repeating: 2, count: 64).base64EncodedString()]
        signed["signature"] = proof
        XCTAssertNotNil(try draft(signed, expected: signed))
        proof["private_path"] = "/Users/example"
        var unsafe = signed
        unsafe["signature"] = proof
        XCTAssertNil(try draft(unsafe, expected: signed))
        let valid = try XCTUnwrap(draft(entry))
        XCTAssertTrue(valid.body.contains("small+4"))
        XCTAssertTrue(valid.destination.absoluteString.contains("small%2B4"))
        XCTAssertNil(try draft(entry, host: "example.invalid"))
        XCTAssertNil(try draft(entry, suffix: "&extra=1"))
        var changed = entry
        changed["model"] = "other"
        XCTAssertNil(try draft(changed))
        var extra = entry
        extra["prompt"] = "must not leave the machine"
        XCTAssertNil(try draft(extra))
    }
}
