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
                    Text("新建测试").font(.largeTitle.bold())
                    Spacer()
                    Button { app.draft = .demo } label: {
                        Label("载入合成示例", systemImage: "play.square.stack")
                    }
                }
                if let device = app.device {
                    Panel(device.chip ?? "本机", icon: "desktopcomputer") {
                        HStack(alignment: .top) {
                            Metric("物理内存", memory(device.physical))
                            Metric("可用内存", memory(device.available))
                            Metric("Metal 建议值", memory(device.metal))
                            Metric("磁盘可用", memory(device.diskFree))
                        }
                        if let os = device.os { Text(os).font(.caption).foregroundStyle(.secondary) }
                    }
                }
                Panel("模型与入口", icon: "cpu") {
                    ModelSelector(side: "A", name: $app.draft.a)
                    Toggle("添加配置 B 对比", isOn: $app.draft.compare)
                    if app.draft.compare {
                        ModelSelector(side: "B", name: $app.draft.b)
                        Picker("对照模式", selection: $app.draft.mode) {
                            Text("使用体验").tag("experience")
                            Text("量化对照").tag("quantization")
                            Text("运行时对照").tag("runtime")
                        }.fixedSize()
                    }
                    if app.draft.a.hasPrefix("demo:") {
                        Label("合成回放使用模拟设备和虚拟时钟，不代表本机实测。", systemImage: "info.circle")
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
            Button("生成预检清单") { app.check() }
                .keyboardShortcut("p", modifiers: [.command, .shift])
                .disabled(!app.draft.valid)
            if !app.draft.valid {
                Text("请填写模型与有效参数").foregroundStyle(.secondary)
            } else if app.preview == nil {
                Text("预检阶段不加载模型").foregroundStyle(.secondary)
            }
            Spacer()
            Button(app.night ? "安排执行" : "立即开始") { app.start() }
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
            TextField("已安装的 Ollama 标签或 MLX-LM 绝对路径", text: $name)
                .textFieldStyle(.roundedBorder)
            Menu("已发现") {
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
                Label("本地目录", systemImage: "folder")
            }
        }
    }
}

@MainActor
private struct TaskOptions: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        Panel("测试内容", icon: "checklist") {
            Picker("预设", selection: $app.draft.preset) {
                ForEach(Preset.allCases) { preset in Text(preset.title).tag(preset) }
            }.pickerStyle(.segmented).labelsHidden()
            Text(app.draft.preset == .studio && app.draft.soakAt == 0
                 ? "日常对比后每档检索 9 题，不进行持续测试。" : app.draft.preset.detail)
                .foregroundStyle(.secondary)
            if app.draft.preset == .studio {
                if app.draft.compare {
                    Toggle("每档另用三份相同文档测速", isOn: $app.draft.sameDocument)
                }
                HStack(spacing: 16) {
                    ForEach(Draft.tiers, id: \.self) { tier in
                        Toggle("\(tier / 1024)K", isOn: selection(tier))
                    }
                    Spacer()
                    Picker("持续测试", selection: $app.draft.soakAt) {
                        Text("关闭").tag(0)
                        ForEach(app.draft.contexts.sorted(), id: \.self) { tier in
                            Text("\(tier / 1024)K").tag(tier)
                        }
                    }.fixedSize()
                }
            }
            if app.draft.preset != .quick {
                Toggle("加测 Python 10 题", isOn: $app.draft.python)
                if app.draft.python && !app.draft.a.hasPrefix("demo:") {
                    TextField("本机 Docker 镜像（包含 @sha256 摘要）", text: $app.draft.image)
                    Text("模型释放后由隔离容器判题。缺失镜像时不下载，候选代码仍存在执行风险。")
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            DisclosureGroup("门槛、复核与数据保留") {
                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        TextField("题目种子（可留空）", text: $app.draft.seed)
                        TextField("正文等待上限（秒）", text: $app.draft.maxTTFT)
                        if app.draft.preset != .quick {
                            TextField("中文最低通过数", text: $app.draft.minZh)
                            if app.draft.python {
                                TextField("Python 最低通过数", text: $app.draft.minPython)
                            }
                        }
                    }
                    if !app.draft.a.hasPrefix("demo:") {
                        HStack {
                            TextField("可选 · 本机容量测量表路径", text: $app.draft.evidenceFile)
                            Button("选择测量表") {
                                let panel = NSOpenPanel()
                                if panel.runModal() == .OK, let url = panel.url {
                                    app.draft.evidenceFile = url.path
                                }
                            }
                        }
                    }
                    Toggle("反序复核与短题重复", isOn: $app.draft.review)
                    Toggle("使用推荐采样档", isOn: $app.draft.recommended)
                    Toggle("在本机留存回答原文，导出仍脱敏", isOn: $app.draft.retainRaw)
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
        Panel("计划预览 · 种子 \(plan.seed)", icon: "gauge.medium") {
            HStack(alignment: .top) {
                Metric("固定请求", "最多 \(plan.workload.requests) 次")
                Metric("长文输入上限", "\(plan.workload.longTokens ?? 0) token")
                if let low = plan.workload.lowerSeconds, let high = plan.workload.upperSeconds {
                    Metric("预计耗时", "\(duration(low)) – \(duration(high))",
                           "最晚约 " + (app.night ? app.window.start : Date())
                            .addingTimeInterval(high).formatted())
                } else {
                    Metric("预计耗时", "待校准", "缺少有效样本")
                }
            }
            if let rounds = plan.workload.soakRounds, rounds > 0 {
                Text("固定请求以外另有 \(rounds) 轮持续测试。").foregroundStyle(.secondary)
            }
            if plan.workload.extrapolated == true {
                Text("部分长文耗时由已测档位外推。").foregroundStyle(.orange)
            }
            Divider()
            ForEach(plan.configs.keys.sorted(), id: \.self) { side in
                if let model = plan.configs[side] {
                    HStack {
                        Text(side).bold()
                        Text([model.backend, model.version].compactMap { $0 }.joined(separator: " "))
                        Text("引擎 " + (model.engine ?? "未知"))
                        Spacer()
                        Text("权重 " + memory(model.weights))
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
                        Text("预算 \(memory(row.risk.budget))　峰值 \(memory(row.risk.peak))")
                        ForEach(row.risk.reasons, id: \.self) { reason in Text(reason) }
                    }.frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
                } label: {
                    HStack {
                        Text("\(row.side) · \(row.context / 1024)K").bold()
                        Spacer()
                        Text("余量 \(memory(row.risk.margin))").monospacedDigit()
                        Text(label(row.risk.level)).foregroundStyle(riskColor(row.risk.level))
                            .frame(width: 85, alignment: .trailing)
                    }
                }
            }
            Divider()
            if plan.safeToSchedule {
                Toggle("安排一次夜间窗口", isOn: $app.night)
                if app.night { NightOptions() }
            } else if plan.canCalibrate {
                Toggle("已复核风险，允许前台校准并逐档重新预检", isOn: $app.calibrate)
                Text("无法安排无人值守测试。").font(.caption).foregroundStyle(.secondary)
            } else {
                Text("请展开风险原因，修改配置或取消相应档位后重新预检。").foregroundStyle(.orange)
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
            TextField("IANA 时区", text: $app.window.zone)
                .textFieldStyle(.roundedBorder)
            HStack {
                DatePicker("开始", selection: $app.window.start)
                DatePicker("截止", selection: $app.window.end)
            }
            .environment(\.timeZone, TimeZone(identifier: app.window.zone) ?? .current)
            Text(app.window.valid ? "请保持应用运行、机器清醒。错过窗口不补跑。" : "请检查时区和起止时刻。")
                .foregroundStyle(.secondary)
        }
    }
}
