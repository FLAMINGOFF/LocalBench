import AppKit
import UniformTypeIdentifiers
import BenchCore
import SwiftUI

private func checkLabel(_ key: String) -> String {
    switch key {
    case "inventory": return tr("核对本机模型", "Checking local artifacts")
    case "preflight": return tr("容量预检与加载", "Checking memory and loading")
    case "inference": return tr("推理性能", "Inference")
    case "quality": return tr("回答质量", "Answer quality")
    case "long_context": return tr("长上下文", "Long context")
    case "efficiency": return tr("能源效率", "Energy efficiency")
    case "stability": return tr("短时稳定性", "Short-run stability")
    case "agent": return tr("智能体与工具", "Agent & tools")
    case "generation_tps": return tr("生成速度", "Generation speed")
    case "ttft_s": return tr("首段时间", "Time to first token")
    case "model": return tr("模型试载", "Model probe")
    case "completed": return tr("体检已完成", "Checkup complete")
    case "verified": return tr("已通过", "Passed")
    case "unverified", "context_unverified": return tr("缺少验证数据", "Unverified")
    case "memory_unverified", "context_memory_unverified", "memory":
        return tr("内存压力、交换增长或采样不全", "Memory pressure, swap growth or missing samples")
    case "wrong_answer", "context_wrong_answer": return tr("检索未全对", "Retrieval errors")
    case "context_blocked", "blocked": return tr("预检或运行未通过", "Preflight or run failed")
    case "incomplete", "context_incomplete": return tr("未完成", "Incomplete")
    case "stopped": return tr("已停止", "Stopped")
    case "release_unverified", "context_release_unverified": return tr("释放未确认", "Release unconfirmed")
    case "thermal": return tr("温控限速", "Thermal pressure")
    case "no_models": return tr("未发现可用本地模型", "No supported local model found")
    default: return checkupDetail(key)
    }
}

@MainActor
struct CheckupPanel: View {
    @EnvironmentObject var app: Workspace
    @State private var backend = "auto"
    @State private var path = ""
    @State private var ceiling = 32768
    @State private var scan = true
    @State private var phase: String?
    @State private var report: CheckupReport?
    @State private var history: [CheckupRecord] = []

    @State private var mode = "standard"
    @State private var subject = "both"
    @State private var comparison: URL?
    @State private var pin = ""
    @State private var portable = false
    @State private var devices = false

    private var modes: some View {
        VStack(alignment: .leading, spacing: 8) {
            Picker(tr("模式", "Mode"), selection: $mode) {
                Text(tr("快速", "Quick")).tag("quick")
                Text(tr("标准", "Standard")).tag("standard")
                Text(tr("专业", "Pro")).tag("pro")
            }.pickerStyle(.segmented)
            Picker(tr("范围", "Scope"), selection: $subject) {
                Text(tr("硬件和模型", "Hardware and model")).tag("both")
                Text(tr("仅测硬件", "Hardware only")).tag("hardware")
                Text(tr("仅测模型", "Model only")).tag("model")
            }.pickerStyle(.segmented)
            Text(modeNote).font(.caption).foregroundStyle(.secondary)
        }.disabled(app.busy)
    }

    private var modeNote: String {
        switch mode {
        case "quick":
            return tr("3 次测速和 3 道题。快速模式不计算总分。", "Three timed calls and three questions. Quick mode has no overall score.")
        case "pro":
            return tr("20 次测速、9 道检索题。硬件持续测试 300 秒。", "20 timed calls and nine retrieval cases. Hardware load runs for 300 seconds.")
        default:
            return tr("10 次测速、3 道检索题。硬件持续测试 60 秒。", "10 timed calls and three retrieval cases. Hardware load runs for 60 seconds.")
        }
    }

    private var referenceControls: some View {
        HStack {
            Button(tr("对照报告", "Compare report")) {
                let dialog = NSOpenPanel()
                dialog.allowedContentTypes = [.json]
                dialog.allowsMultipleSelection = false
                if dialog.runModal() == .OK { comparison = dialog.url }
            }
            if let file = comparison {
                Text(file.lastPathComponent).lineLimit(1)
                Button(tr("移除", "Remove")) { comparison = nil }
            }
            Spacer()
            if let report {
                Button(tr("导出体检", "Export checkup")) { export(report.run) }
            }
        }.disabled(app.busy)
    }

    private func export(_ run: String) {
        let dialog = NSSavePanel()
        dialog.allowedContentTypes = [.json]
        dialog.nameFieldStringValue = "checkup-\(run.prefix(10)).json"
        guard dialog.runModal() == .OK, let url = dialog.url else { return }
        app.perform {
            let data = try await app.cli.invoke(app.executable, args: ["checkup-show", run])
            try data.write(to: url, options: .atomic)
        }
    }

    private var modelOptions: some View {
        DisclosureGroup(tr("参考模型与探测范围", "Reference model and probe limits")) {
            HStack {
                Picker(tr("后端", "Backend"), selection: $backend) {
                    Text(tr("自动", "Automatic")).tag("auto")
                    Text("GGUF").tag("gguf")
                    Text("MLX").tag("mlx")
                    Text("Ollama").tag("ollama")
                }.fixedSize()
                if backend != "auto" {
                    TextField(tr("文件路径、目录或标签", "File path, directory or tag"), text: $path)
                        .textFieldStyle(.roundedBorder)
                }
            }
            TextField(tr("固定模型 SHA-256（可选）", "Pin model SHA-256 (optional)"), text: $pin)
                .textFieldStyle(.roundedBorder)
            if mode != "quick" {
                HStack {
                    Picker(tr("窗口上限", "Context ceiling"), selection: $ceiling) {
                        ForEach([8192, 16384, 32768, 65536, 131072], id: \.self) { n in
                            Text("\(n / 1024)K").tag(n)
                        }
                    }.fixedSize()
                    Toggle(tr("依次试载其他本地模型", "Probe other local models in order"), isOn: $scan)
                }
                if backend == "gguf" || backend == "auto" {
                    Toggle(tr("另测 GGUF 纯 CPU 和 GPU 卸载", "Compare GGUF CPU and GPU offload"), isOn: $devices)
                    Toggle(tr("统一使用文本工具协议", "Use portable text tools throughout"), isOn: $portable)
                }
                Text(tr("基准固定为 8K。较高档必须先通过长度、检索、内存和释放检查。额外试载可能需要较长时间。",
                        "The benchmark is fixed at 8K. Each higher tier requires length, retrieval, memory and cleanup checks. Additional probes can take time."))
                    .font(.caption).foregroundStyle(.secondary)
            }
        }.disabled(app.busy)
    }

    var body: some View {
        Panel(tr("本机能力与容量", "On-device capability and capacity"), icon: "gauge.with.dots.needle.67percent") {
            modes
            HStack {
                Button(tr("一键 AI 体检", "Run AI checkup"), action: run)
                    .buttonStyle(.borderedProminent).controlSize(.large)
                    .disabled(app.busy || (subject != "hardware" && backend != "auto" && path.isEmpty))
                if let phase {
                    ProgressView().controlSize(.small)
                    Text(phase).lineLimit(2)
                    Spacer()
                    Button(tr("停止", "Stop"), role: .destructive) { app.signal(stop: true) }
                }
            }
            Text(tr("默认从可识别的最小本地模型开始。逐档预检，单个加载，自动释放。请保持前台运行。不会下载模型。",
                    "Starts with the smallest recognized local model. Each step checks memory, runs alone and unloads. Keep the app open. No downloads."))
                .font(.callout).foregroundStyle(.secondary)
            if subject != "hardware" { modelOptions }
            referenceControls
        }
        if let report { CheckupResults(data: report) }
        Panel(tr("体检记录", "Checkup history"), icon: "clock.arrow.circlepath") {
            Button(tr("读取历史", "Load history")) { app.perform { try await readHistory() } }
            ForEach(history) { item in
                HStack {
                    Text(labDate(item.created))
                    Text(item.model ?? item.chip).lineLimit(1)
                    Spacer()
                    Text(item.grade ?? checkLabel(item.status))
                    Button(tr("查看", "View")) { app.perform { try await read(item.run) } }
                }
            }
        }.disabled(app.busy)
    }

    private func readHistory() async throws {
        history = try await app.cli.query([CheckupRecord].self, at: app.executable, args: ["checkup-history"])
    }

    private func read(_ id: String) async throws {
        report = try await app.cli.query(CheckupReport.self, at: app.executable, args: ["checkup-show", id])
    }

    private func run() {
        var args = ["checkup", "--events", "--mode", mode]
        if subject != "model" { args.append(subject == "hardware" ? "--hardware-only" : "--hardware") }
        if let file = comparison { args += ["--compare", file.path] }
        if subject != "hardware" {
            if mode != "quick" {
                if ceiling > 8192 { args += ["--probe-context", "--context", String(ceiling)] }
                if scan { args.append("--probe-models") }
                if devices && (backend == "gguf" || backend == "auto") { args.append("--devices") }
                if portable { args += ["--agent-mode", "portable"] }
            }
            if backend != "auto" { args += ["--backend", backend, "--model", path] }
            if !pin.isEmpty { args += ["--reference", pin] }
        }
        app.perform {
            var runID: String?
            phase = checkLabel("inventory")
            report = nil
            app.running = true
            defer { phase = nil; app.running = false }
            try await app.cli.invoke(app.executable, args: args) { event in
                if let id = event.run { runID = id }
                if let name = event.phase {
                    var title = checkLabel(name)
                    if let n = event.context { title += " · \(n / 1024)K" }
                    if let i = event.completed, let n = event.total { title += " · \(i)/\(n)" }
                    if let model = event.model { title += " · " + model }
                    phase = title
                }
            }
            guard let id = runID else { throw CLIError(tr("体检未返回编号", "Missing checkup ID")) }
            try await read(id)
            try await readHistory()
        }
    }
}

@MainActor
private struct CheckupResults: View {
    let data: CheckupReport

    var body: some View {
        Panel(checkLabel(data.status), icon: "checklist") {
            Text([data.chip, data.model, data.identity.quantization].compactMap { $0 }.joined(separator: " · "))
                .font(.headline).textSelection(.enabled)
            if data.status == "no_models" {
                Text(tr("在参考模型中选择已安装的 Ollama 标签、MLX 目录或 GGUF 文件，并检查运行时。",
                        "Select an installed Ollama tag, MLX directory or GGUF file and check its runtime."))
            } else if data.hardwareOnly != true {
                overview
                details
            }
        }
        if let hardware = data.hardware { HardwareScores(hardware: hardware) }
        if let comparison = data.comparison { CheckupComparison(comparison: comparison) }
        if data.status == "completed" && data.hardwareOnly != true {
            modelSummary
            Panel(tr("协议评分 · 100 分", "Protocol scores · out of 100"), icon: "chart.bar.xaxis") {
                ForEach(data.scores) { score in
                    HStack {
                        Text(checkLabel(score.axis)).frame(width: 154, alignment: .leading)
                        Text("\(score.weight)%").foregroundStyle(.secondary).frame(width: 38)
                        if let value = score.value {
                            ProgressView(value: value, total: 100)
                            Text(String(format: "%.1f", value)).monospacedDigit().frame(width: 54)
                        } else {
                            Spacer()
                            Text(reason(score.axis)).font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
                if data.overall == nil {
                    Text(tr("六项证据齐全后才计算总分。能效需要连续功耗数据。",
                            "Overall score requires all six dimensions. Energy needs continuous power data."))
                        .font(.caption).foregroundStyle(.secondary)
                }
                if let previous = data.previous {
                    Text(tr("对照上次同配置体检", "Previous matching checkup") + " · " + String(previous.prefix(12)))
                    if data.regressions.isEmpty { Text(tr("可比指标无回退警报", "No alerts for comparable metrics")) }
                    ForEach(data.regressions) { alert in
                        Text(checkLabel(alert.metric) + String(format: "  %.2f → %.2f  (%+.1f%@)",
                             alert.before, alert.after, alert.change, alert.unit))
                            .foregroundStyle(.orange).monospacedDigit()
                    }
                }
            }
        }
    }

    private func reason(_ axis: String) -> String {
        guard let key = data.missingReasons?[axis] else { return tr("缺少证据", "Insufficient evidence") }
        return checkLabel(key)
    }

    private var modelSummary: some View {
        Panel(tr("模型能力分", "Model capability"), icon: "brain") {
            HStack {
                Metric(tr("模型能力分", "Model capability"), data.modelScore.map { String(format: "%.1f", $0) } ?? "—")
                Metric(tr("模式", "Mode"), checkLabel(data.mode ?? "standard"))
                Metric(tr("工具协议", "Tool protocol"), checkLabel(data.agentMode ?? "native"))
            }
            Text(tr("回答质量 50%、长文 30%、工具 20%。文本协议只测 JSON 调用决策。",
                    "Quality 50%, retrieval 30%, tools 20%. Text tools test JSON decisions only."))
                .font(.caption).foregroundStyle(.secondary)
            if let key = data.probeReason {
                Text(checkLabel(key)).foregroundStyle(.orange)
            }
            if let probes = data.devices {
                ForEach(probes) { probe in
                    Text([probe.device.uppercased(), probe.generationTps.map(rate) ?? checkLabel(probe.status)].joined(separator: " · "))
                }
            }
        }
    }

    private var overview: some View {
        HStack {
            Metric(tr("能力等级", "Grade"), data.grade ?? "—", data.overall.map { String(format: "%.1f / 100", $0) })
            Metric(tr("生成速度", "Generation"), data.generationTps.map(rate) ?? "—")
            Metric(tr("已通过窗口", "Verified window"), data.verifiedContext.map { "\($0 / 1024)K" } ?? "—")
            Metric(tr("最大已载权重", "Largest tested"), gib(data.largestModel.map { $0.weights / 1073741824 }))
        }
    }

    private var detailLines: [String] {
        var lines: [String] = []
        if let largest = data.largestModel {
            let title = tr("已试载", "Load tested")
            lines.append([title, largest.model, largest.quantization ?? "—"].joined(separator: " · "))
        }
        if data.status == "completed", let n = data.verifiedContext {
            let fields: [String] = [tr("实测起点", "Measured starting point"), data.model ?? "—",
                                     data.identity.quantization ?? "—", "\(n / 1024)K"]
            lines.append(fields.joined(separator: " · "))
        }
        if !data.bottlenecks.isEmpty {
            let fields: [String] = [tr("需关注", "Review")] + data.bottlenecks.map(checkLabel)
            lines.append(fields.joined(separator: " · "))
        }
        return lines
    }

    @ViewBuilder private var details: some View {
        ForEach(detailLines, id: \.self) { line in Text(line) }
        if let failure = data.failure {
            let title = tr("已中止后续探测", "Further probes halted")
            Text("\(title) · \(failure)").foregroundStyle(.orange)
        }
        Text(tr("仅表示本轮测试通过的最高档。短时稳定性不代表长时间负载。评分同时受模型和硬件影响。",
                "Limits cover tested tiers only. Short runs cannot establish long-term stability. Scores reflect both model and hardware."))
            .font(.caption).foregroundStyle(.secondary)
        fingerprints
    }

    private var probeLines: [String] {
        var lines: [String] = []
        for item in data.contexts {
            lines.append("\(item.context / 1024)K · \(checkLabel(item.status))")
        }
        for item in data.models {
            let size = gib(item.weights / 1073741824.0)
            lines.append([item.model, size, checkLabel(item.status)].joined(separator: " · "))
        }
        if let j = data.telemetry.joulesPerToken {
            let power = data.telemetry.sources?["power_w"] ?? "—"
            lines.append([String(format: "%.3f J/token", j), power].joined(separator: " · "))
        }
        return lines
    }

    private var fingerprints: some View {
        DisclosureGroup(tr("查看探测与指纹", "Probe results and fingerprints")) {
            let lines = probeLines
            ForEach(lines.indices, id: \.self) { index in Text(lines[index]) }
            Text("SHA-256 · " + (data.identity.digest ?? "—")).font(.caption).textSelection(.enabled)
            Text("LocalBench · " + data.fingerprint).font(.caption).textSelection(.enabled)
        }
    }
}
