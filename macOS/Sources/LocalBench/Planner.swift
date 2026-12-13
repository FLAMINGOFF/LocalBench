import AppKit
import BenchCore
import SwiftUI

@MainActor
struct Planner: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    Text(tr("新建测试", "New test")).font(.largeTitle.bold())
                    Spacer()
                    PresetButton(lab: false)
                    Button { app.draft = .demo } label: {
                        Label(tr("载入合成示例", "Load synthetic demo"), systemImage: "play.square.stack")
                    }
                }
                if let device = app.device {
                    Panel(device.chip ?? tr("本机", "This Mac"), icon: "desktopcomputer") {
                        HStack(alignment: .top) {
                            Metric(tr("物理内存", "Physical memory"), memory(device.physical))
                            Metric(tr("可用内存", "Available"), memory(device.available))
                            Metric(tr("Metal 建议值", "Metal limit"), memory(device.metal))
                            Metric(tr("磁盘可用", "Free storage"), memory(device.diskFree))
                        }
                        if let os = device.os { Text(os).font(.caption).foregroundStyle(.secondary) }
                    }
                }
                Panel(tr("模型与入口", "Models & backends"), icon: "cpu") {
                    ModelSelector(side: "A", name: $app.draft.a)
                    if app.models.isEmpty {
                        HStack {
                            Text(tr("未发现本地标签，可选择 MLX 目录。", "No local tags found. Choose an MLX folder.")).foregroundStyle(.secondary)
                            Button(tr("设置与诊断", "Settings & diagnostics")) { app.page = .preferences }
                            Button(tr("GGUF 或本机服务", "GGUF or local service")) { app.selectLab(.gguf) }
                        }
                    }
                    Toggle(tr("添加配置 B 对比", "Add setup B"), isOn: $app.draft.compare)
                    if app.draft.compare {
                        ModelSelector(side: "B", name: $app.draft.b)
                        Picker(tr("对照模式", "Comparison"), selection: $app.draft.mode) {
                            Text(tr("使用体验", "Experience")).tag("experience")
                            Text(tr("量化对照", "Quantization")).tag("quantization")
                            Text(tr("运行时对照", "Runtime")).tag("runtime")
                        }.fixedSize()
                    }
                    if app.draft.a.hasPrefix("demo:") {
                        Label(tr("合成回放使用模拟设备和虚拟时钟，不代表本机实测。", "Synthetic replay uses simulated hardware and a virtual clock."), systemImage: "info.circle")
                            .foregroundStyle(.orange)
                    }
                }
                TaskOptions()
                if let preview = app.preview {
                    PreviewPanel(plan: preview)
                }
            }
            .padding(24).disabled(app.busy)
        }
        Divider()
        HStack {
            Button(tr("生成预检清单", "Run preflight")) { app.check() }
                .keyboardShortcut("p", modifiers: [.command, .shift])
                .disabled(!app.draft.valid)
            if !app.draft.valid {
                Text(tr("请填写模型与有效参数", "Enter a model and valid settings")).foregroundStyle(.secondary)
            } else if app.preview == nil {
                Text(tr("预检阶段不加载模型", "Preflight does not load models")).foregroundStyle(.secondary)
            }
            Spacer()
            Button(app.night ? tr("安排执行", "Schedule") : tr("立即开始", "Start now")) { app.start() }
                .buttonStyle(.borderedProminent)
                .disabled(!mayStart)
        }
        .padding().controlSize(.large).disabled(app.busy)
    }

    private var mayStart: Bool {
        guard let plan = app.preview else { return false }
        if app.night { return plan.safeToSchedule && app.window.valid }
        return plan.safeToSchedule || (plan.canCalibrate && app.calibrate)
    }
}

@MainActor
private struct ModelSelector: View {
    @EnvironmentObject var app: Workspace
    let side: String
    @Binding var name: String

    var body: some View {
        HStack {
            Text(side).bold().foregroundStyle(.teal).frame(width: 18)
            TextField(tr("已安装的 Ollama 标签或 MLX-LM 绝对路径", "Installed Ollama tag or absolute MLX-LM path"), text: $name)
                .textFieldStyle(.roundedBorder)
            Menu(tr("已发现", "Discovered")) {
                ForEach(app.models, id: \.name) { model in
                    Button((model.backend ?? "") + " · " + model.name) { name = model.name }
                }
            }.fixedSize().disabled(app.models.isEmpty)
            Button {
                let panel = NSOpenPanel()
                panel.canChooseFiles = false
                panel.canChooseDirectories = true
                if panel.runModal() == .OK, let url = panel.url { name = url.path }
            } label: {
                Label(tr("本地目录", "Local folder"), systemImage: "folder")
            }
        }
    }
}

@MainActor
private struct TaskOptions: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        Panel(tr("测试内容", "Test scope"), icon: "checklist") {
            Picker(tr("预设", "Preset"), selection: $app.draft.preset) {
                ForEach(Preset.allCases) { preset in Text(preset.title).tag(preset) }
            }.pickerStyle(.segmented).labelsHidden()
            Text(app.draft.preset == .studio && app.draft.soakAt == 0
                 ? tr("日常对比后每档检索 9 题，不进行持续测试。", "After the daily test, run 9 retrieval tasks per context without an endurance test.") : app.draft.preset.detail)
                .foregroundStyle(.secondary)
            if app.draft.preset == .studio {
                if app.draft.compare {
                    Toggle(tr("每档另用三份相同文档测速", "Time three identical documents at each context"), isOn: $app.draft.sameDocument)
                }
                HStack(spacing: 16) {
                    ForEach(Draft.tiers, id: \.self) { tier in
                        Toggle("\(tier / 1024)K", isOn: selection(tier))
                    }
                    Spacer()
                    Picker(tr("持续测试", "Endurance"), selection: $app.draft.soakAt) {
                        Text(tr("关闭", "Close")).tag(0)
                        ForEach(app.draft.contexts.sorted(), id: \.self) { tier in
                            Text("\(tier / 1024)K").tag(tier)
                        }
                    }.fixedSize()
                }
            }
            if app.draft.preset != .quick {
                Toggle(tr("加测 Python 10 题", "Include 10 Python questions"), isOn: $app.draft.python)
                if app.draft.python && !app.draft.a.hasPrefix("demo:") {
                    TextField(tr("本机 Docker 镜像（包含 @sha256 摘要）", "Local Docker image including @sha256 digest"), text: $app.draft.image)
                    Text(tr("模型释放后由隔离容器判题。缺失镜像时不下载，候选代码仍存在执行风险。", "An isolated container grades code after model release. Missing images are never downloaded. Running generated code carries risks."))
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            DisclosureGroup(tr("门槛、复核与数据保留", "Thresholds, review & retention")) {
                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        TextField(tr("题目种子（可留空）", "Seed (optional)"), text: $app.draft.seed)
                        TextField(tr("正文等待上限（秒）", "Max time to first text (s)"), text: $app.draft.maxTTFT)
                        if app.draft.preset != .quick {
                            TextField(tr("中文最低通过数", "Min. Chinese correct"), text: $app.draft.minZh)
                            if app.draft.python {
                                TextField(tr("Python 最低通过数", "Min. Python correct"), text: $app.draft.minPython)
                            }
                        }
                    }
                    if !app.draft.a.hasPrefix("demo:") {
                        HStack {
                            TextField(tr("可选 · 本机容量测量表路径", "Optional local capacity table"), text: $app.draft.evidenceFile)
                            Button(tr("选择测量表", "Choose table")) {
                                let panel = NSOpenPanel()
                                if panel.runModal() == .OK, let url = panel.url {
                                    app.draft.evidenceFile = url.path
                                }
                            }
                        }
                    }
                    Toggle(tr("反序复核与短题重复", "Reverse-order review and short repeats"), isOn: $app.draft.review)
                    Toggle(tr("使用推荐采样档", "Recommended sampling"), isOn: $app.draft.recommended)
                    Toggle(tr("在本机留存回答原文，导出仍脱敏", "Keep raw replies on this Mac. Exports stay redacted."), isOn: $app.draft.retainRaw)
                }.padding(.top, 8)
            }
        }
        .textFieldStyle(.roundedBorder)
    }

    private func selection(_ tier: Int) -> Binding<Bool> {
        Binding(get: { app.draft.contexts.contains(tier) }, set: { included in
            if included {
                app.draft.contexts.insert(tier)
            } else if app.draft.contexts.count > 1 {
                app.draft.contexts.remove(tier)
                if app.draft.soakAt == tier { app.draft.soakAt = 0 }
            }
        })
    }
}

@MainActor
private struct PreviewPanel: View {
    @EnvironmentObject var app: Workspace
    let plan: PlanPreview

    var body: some View {
        Panel(tr("计划预览 · 种子 \(plan.seed)", "Preview · Seed \(plan.seed)"), icon: "gauge.medium") {
            HStack(alignment: .top) {
                Metric(tr("固定请求", "Fixed requests"), tr("最多 \(plan.workload.requests) 次", "Up to \(plan.workload.requests)"))
                Metric(tr("长文输入上限", "Long input limit"), "\(plan.workload.longTokens ?? 0) token")
                if let low = plan.workload.lowerSeconds, let high = plan.workload.upperSeconds {
                    Metric(tr("预计耗时", "Estimated time"), "\(duration(low)) – \(duration(high))",
                           tr("最晚约 ", "At most ") + (app.night ? app.window.start : Date())
                            .addingTimeInterval(high).formatted())
                } else {
                    Metric(tr("预计耗时", "Estimated time"), tr("待校准", "Needs calibration"), tr("缺少有效样本", "No valid samples"))
                }
            }
            if let rounds = plan.workload.soakRounds, rounds > 0 {
                Text(tr("固定请求以外另有 \(rounds) 轮持续测试。", "Plus \(rounds) endurance rounds.")).foregroundStyle(.secondary)
            }
            if plan.workload.extrapolated == true {
                Text(tr("部分长文耗时由已测档位外推。", "Some long-context times are extrapolated from measured levels.")).foregroundStyle(.orange)
            }
            Divider()
            ForEach(plan.configs.keys.sorted(), id: \.self) { side in
                if let model = plan.configs[side] {
                    HStack {
                        Text(side).bold()
                        Text([model.backend, model.version].compactMap { $0 }.joined(separator: " "))
                        Text(tr("引擎 ", "Engine ") + (model.engine ?? tr("未知", "Unknown")))
                        Spacer()
                        Text(tr("权重 ", "Weights ") + memory(model.weights))
                        if let digest = model.digest {
                            Text(String(digest.prefix(10))).font(.caption.monospaced())
                                .help(digest).textSelection(.enabled)
                        }
                    }
                    .foregroundStyle(.secondary)
                }
            }
            ForEach(plan.rows) { row in
                DisclosureGroup {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(tr("预算 \(memory(row.risk.budget))　峰值 \(memory(row.risk.peak))", "Budget \(memory(row.risk.budget)) · Peak \(memory(row.risk.peak))"))
                        ForEach(row.risk.reasons, id: \.self) { reason in Text(reason) }
                    }.frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
                } label: {
                    HStack {
                        Text("\(row.side) · \(row.context / 1024)K").bold()
                        Spacer()
                        Text(tr("余量 \(memory(row.risk.margin))", "Margin \(memory(row.risk.margin))")).monospacedDigit()
                        Text(label(row.risk.level)).foregroundStyle(riskColor(row.risk.level))
                            .frame(width: 85, alignment: .trailing)
                    }
                }
            }
            Divider()
            if plan.safeToSchedule {
                Toggle(tr("安排一次夜间窗口", "Schedule one overnight window"), isOn: $app.night)
                if app.night { NightOptions() }
            } else if plan.canCalibrate {
                Toggle(tr("已复核风险，允许前台校准并逐档重新预检", "I reviewed the risks and allow foreground calibration with preflight checks at each level."), isOn: $app.calibrate)
                Text(tr("无法安排无人值守测试。", "Unattended testing unavailable.")).font(.caption).foregroundStyle(.secondary)
            } else {
                Text(tr("请展开风险原因，修改配置或取消相应档位后重新预检。", "Review the risk details, change your setup or remove affected levels, then run preflight again.")).foregroundStyle(.orange)
            }
        }
    }

    private func riskColor(_ risk: String) -> Color {
        switch risk {
        case "ok": return .teal
        case "blocked": return .red
        default: return .orange
        }
    }
}

@MainActor
private struct NightOptions: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            TextField(tr("IANA 时区", "IANA time zone"), text: $app.window.zone)
                .textFieldStyle(.roundedBorder)
            HStack {
                DatePicker(tr("开始", "Start"), selection: $app.window.start)
                DatePicker(tr("截止", "End"), selection: $app.window.end)
            }
            .environment(\.timeZone, TimeZone(identifier: app.window.zone) ?? .current)
            Text(app.window.valid ? tr("请保持应用运行、机器清醒。错过窗口不补跑。", "Keep the app open and this Mac awake. Missed windows are skipped.") : tr("请检查时区和起止时刻。", "Check the time zone, start and end dates."))
                .foregroundStyle(.secondary)
        }
    }
}
