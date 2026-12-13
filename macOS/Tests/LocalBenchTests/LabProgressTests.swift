import BenchCore
import Foundation
import XCTest
@testable import LocalBench

final class LabProgressTests: XCTestCase {
    func testStreamingOutputIsBoundedAndResetsBetweenTasks() throws {
        var live = LabProgress()
        func event(_ fields: [String: Any]) throws -> Event {
            try decode(Event.self, from: JSONSerialization.data(withJSONObject: fields))
        }
        live.receive(try event(["phase": "case", "round": 1, "case_id": "a",
                                "case_index": 2, "case_total": 4, "cases": 1]))
        XCTAssertEqual(live.fraction, 0.25)
        live.receive(try event(["phase": "preview", "round": 1, "preview": String(repeating: "a", count: 5000)]))
        XCTAssertEqual(live.visibleOutput.count, 4096)
        live.receive(try event(["phase": "case", "round": 1, "case_id": "b"]))
        XCTAssertEqual(live.visibleOutput, "")
        live.receive(try event(["phase": "soak", "suite": "soak", "elapsed_s": 30, "duration_s": 60, "requests": 4]))
        XCTAssertEqual(live.fraction, 0.5)
        XCTAssertNil(live.caseId)
    }
}
