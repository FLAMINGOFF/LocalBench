import AppKit
import BenchCore
import ImageIO
import SwiftUI
import UniformTypeIdentifiers
import XCTest
@testable import LocalBench

/// Opt-in only. Uses fixed synthetic fixtures, never machine reports, paths, live sensors or user history.
final class ScreenshotTests: XCTestCase {
    @MainActor
    func testNativeGallery() async throws {
        let env = ProcessInfo.processInfo.environment
        guard let path = env["LOCALBENCH_SCREENSHOTS"], path.hasPrefix("/") else {
            throw XCTSkip("Set LOCALBENCH_SCREENSHOTS to an absolute output directory to render the gallery.")
        }
        let folder = URL(fileURLWithPath: path, isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        _ = NSApplication.shared
        let defaults = UserDefaults.standard
        let language = defaults.object(forKey: "appLanguage")
        defer { defaults.set(language, forKey: "appLanguage") }
        defaults.set("zh", forKey: "appLanguage")
        let app = Workspace()
        guard app.library.favorites.isEmpty, app.library.plans.isEmpty else {
            throw XCTSkip("Run the screenshot test using an empty test preferences domain.")
        }
        app.showGuide = true
        var sensors = [DashboardReading]()
        for i in 0..<30 {
            let t = Double(i)
            let cpu = 36 + 9 * cos(0.56 * t) + 7 * sin(t)
            let gpu = 22 + 11 * cos(t) + 48 * exp(-pow(t - 19, 2) / 33)
            let memory = 40 + t / 3 + 1.5 * sin(t * 0.55)
            sensors.append(DashboardReading(cpu: cpu, gpu: gpu, memory: memory))
        }
        app.dashboardMonitor.setFixture(sensors)
        app.device = try decode(Device.self, from: Data("""
        {"chip":"合成演示 · 示例设备","physical":34359738368,"available":25769803776,
         "disk_free":274877906944,"metal":23622320128,"version":"0.7.0","os":"macOS · Synthetic demo"}
        """.utf8))
        app.insights = try decode(Insights.self, from: Data("""
        {"chip":"Synthetic demo","memory_gib":32,"budget_gib":18,"reserve_gib":6,"available_gib":24,
         "families":[],"records":[],"trends":[],"comparisons":[],"recommendations":[],"caveat":""}
        """.utf8))
        let report = try Self.exampleReport()
        let frames = ["home", "lab", "progress", "focus", "results", "charts", "plan", "dark"]
        let gif = folder.appendingPathComponent("walkthrough.gif")
        let output = try XCTUnwrap(CGImageDestinationCreateWithURL(
            gif as CFURL, UTType.gif.identifier as CFString, frames.count, nil))
        let looping = [kCGImagePropertyGIFDictionary as String: [kCGImagePropertyGIFLoopCount as String: 0]]
        CGImageDestinationSetProperties(output, looping as CFDictionary)
        let timing = [kCGImagePropertyGIFDictionary as String: [kCGImagePropertyGIFDelayTime as String: 2.6]]
        for name in frames {
            let frame = try await render(name: name, app: app, report: report)
            let png = try XCTUnwrap(frame.representation(using: .png, properties: [:]))
            XCTAssertGreaterThan(png.count, 20_000, "Missing content in \(name)")
            try png.write(to: folder.appendingPathComponent(name + ".png"), options: .atomic)
            let image = try XCTUnwrap(frame.cgImage)
            CGImageDestinationAddImage(output, image, timing as CFDictionary)
        }
        XCTAssertTrue(CGImageDestinationFinalize(output))
    }

    @MainActor
    private func render(name: String, app: Workspace, report: LabReport) async throws -> NSBitmapImageRep {
        let size = NSSize(width: 1240, height: 880)
        app.running = false
        app.busy = false
        app.labPlan = nil
        switch name {
        case "home", "dark": app.page = .home
        case "lab":
            app.page = .lab
            app.labTab = .setup
            app.labDraft.suites = [.performance, .math, .logic, .code, .long, .vision]
            app.labPlan = try decode(LabPlan.self, from: Data("""
            {"models":2,"rows":12,"rounds":36,"cases":90,"requests":98,"soak_seconds":0,
             "warnings":["合成回放使用虚拟时间。"]}
            """.utf8))
        case "progress", "focus":
            app.labLive = try Self.progress()
            app.running = true
            app.focusRun = name == "focus"
            app.runStarted = app.labLive.started
            app.busy = true
        case "results":
            app.labReport = report
            app.labTab = .results
        case "plan":
            app.page = .plan
            app.draft = .demo
        default: break
        }
        let screen = Group {
            if name == "charts" {
                VStack(alignment: .leading, spacing: 12) {
                    Label("LocalBench · 合成回放 · 仅供界面演示", systemImage: "info.circle.fill")
                        .font(.headline).foregroundStyle(.orange)
                    LabCharts(report: report)
                }.padding(24)
            } else {
                Dashboard()
            }
        }
        .environmentObject(app)
        .environment(\.locale, Locale(identifier: "zh-Hans"))
        .environment(\.colorScheme, name == "dark" ? .dark : .light)
        .tint(.teal)
        .frame(width: size.width, height: size.height)
        .background(Color(nsColor: .windowBackgroundColor))
        let host = NSHostingView(rootView: screen)
        let window = NSWindow(contentRect: NSRect(origin: .zero, size: size),
                              styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.appearance = NSAppearance(named: name == "dark" ? .darkAqua : .aqua)
        window.contentView = host
        window.orderFront(nil)
        defer { window.orderOut(nil); window.close() }
        host.layoutSubtreeIfNeeded()
        try await Task.sleep(nanoseconds: 500_000_000)
        host.layoutSubtreeIfNeeded()
        host.displayIfNeeded()
        let rep = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
        host.cacheDisplay(in: host.bounds, to: rep)
        return rep
    }

    private static func progress() throws -> LabProgress {
        var state = LabProgress()
        state.started = Date().addingTimeInterval(-32)
        state.run = "synthetic-example"
        state.model = "demo:b"
        state.suite = "logic"
        state.caseId = "example-06"
        state.round = 2
        state.caseIndex = 6
        state.caseTotal = 10
        state.completed = 22
        state.total = 36
        for i in 0..<64 {
            let t = Double(i) / 2
            let wave = sin(t / 2) + 0.35 * cos(t * 2.3)
            let point: [String: Double] = [
                "elapsed_s": t, "cpu_pct": 24 + 6 * wave, "gpu_pct": 77 + 11 * sin(t / 3),
                "memory_used_bytes": (14 + t / 40 + 0.04 * wave) * 1_073_741_824,
                "power_w": 22 + 4 * wave, "temperature_c": 52 + t / 2 + 0.4 * wave,
                "bandwidth_gbps": 105 + 15 * cos(t / 3)
            ]
            let bytes = try JSONSerialization.data(withJSONObject: point)
            state.telemetry.append(try decode(LabTelemetrySample.self, from: bytes))
        }
        return state
    }

    private static func exampleReport() throws -> LabReport {
        var rows = [[String: Any]]()
        let suites = ["performance", "math", "logic", "code", "long", "vision"]
        for (i, model) in ["demo:a", "demo:b"].enumerated() {
            for (j, suite) in suites.enumerated() {
                let speed = i == 0 ? 45.2 : 37.9
                let score = ((i + j) % 4) + 6
                let metric: [String: Any] = ["mean": speed, "low": speed - 2, "high": speed + 2, "n": 3]
                var metrics: [String: Any] = ["generation_tps": metric]
                if j > 0 { metrics["accuracy"] = ["mean": Double(score) / 10, "n": 3] }
                let call: [String: Any] = ["generation_tps": speed, "generation_source": "synthetic",
                                           "prompt_tokens": 512, "completion_tokens": 128]
                let row: [String: Any] = [
                    "model": model, "suite": suite, "status": "complete", "count": 3,
                    "errors": 0, "passed": j > 0 ? score : 0, "judged": j > 0 ? 10 : 0,
                    "metrics": metrics, "workload": suite, "samples": [["calls": [call]]]
                ]
                rows.append(row)
            }
        }
        var points = [[String: Any]]()
        for (index, speed) in [45.2, 43.5, 39.7, 32.1, 23.4].enumerated() {
            let length = 2048 << index
            points.append(["x": length, "label": String(length), "y": speed, "error_rate": 0])
        }
        let curve: [String: Any] = ["kind": "context", "model": "demo:a", "suite": "performance",
                                    "metric": "generation_tps", "points": points]
        let data: [String: Any] = [
            "run": "synthetic-example", "created": "2026-01-01T12:00:00Z", "version": "0.7.0",
            "backend": "demo", "status": "complete", "synthetic": true, "rows": rows,
            "settings": ["context": 8192, "repeat": 3, "seed": 42], "curves": [curve]
        ]
        return try decode(LabReport.self, from: JSONSerialization.data(withJSONObject: data))
    }
}
