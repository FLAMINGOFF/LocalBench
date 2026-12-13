import AppKit
import BenchCore
import SwiftUI
import UniformTypeIdentifiers

@MainActor
struct LabSetup: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        let draft = app.labDraft
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    LabModels()
                    LabSuites()
                    LabOptions()
                    LabTuningPanel()
                    ExperimentControls()
                    SleepToggle()
                }.padding(22)
            }
            Divider()
            if let plan = app.labPlan { LabPlanSummary(plan: plan) }
            HStack(spacing: 14) {
                if let error = draft.issue {
                    Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.orange)
                } else {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(tr("\(draft.models.count) 个模型 · \(draft.suites.count) 套评测 · 重复 \(draft.repeats) 次", "\(draft.models.count) models · \(draft.suites.count) suites · \(draft.repeats) repeats"))
                            .font(.headline)
                        Text(draft.sweep ? tr("执行时查找已有量化版本，实际模型数以结果为准。", "Existing quantizations will be discovered at launch. See the report for the final model count.") : tr("模型按队列顺序依次执行。", "Models run in queue order."))
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }
                Spacer()
                PresetButton(lab: true)
                Button(tr("预览工作量", "Preview workload")) { app.previewLabPlan() }
                    .disabled(draft.issue != nil)
                Button { app.startLab() } label: {
                    Label(draft.backend == .demo ? tr("运行合成示例", "Run synthetic demo") : tr("开始评测", "Start benchmark"), systemImage: "play.fill")
                }
                .buttonStyle(.borderedProminent).controlSize(.large).disabled(draft.issue != nil)
                .keyboardShortcut(.return, modifiers: .command)
            }.padding()
        }.disabled(app.busy)
        .onDisappear { if !app.running { app.sleepAfterRun = false } }
        .sheet(item: $app.labModelInfo) { info in LabModelDetails(info: info) }
    }
}

@MainActor
private struct LabModels: View {
    @EnvironmentObject var app: Workspace
    @State private var name = ""

    private var backend: Binding<LabBackend> {
        Binding(get: { app.labDraft.backend }, set: { next in
            guard next != app.labDraft.backend else { return }
            name = ""
            app.labDiscovered = []
            app.labDraft.choose(next)
        })
    }

    var body: some View {
        Panel(tr("模型队列", "Model queue"), icon: "square.stack.3d.up") {
            HStack {
                Picker(tr("入口", "Backend"), selection: backend) {
                    ForEach(LabBackend.allCases) { source in Text(source.title).tag(source) }
                }.fixedSize()
                if app.labDraft.backend.endpoint != nil {
                    TextField(tr("本机 API 地址", "Local API URL"), text: $app.labDraft.endpoint)
                        .onChange(of: app.labDraft.endpoint) { _ in app.labDiscovered = [] }
                } else {
                    Spacer()
                }
                if app.labDraft.backend != .demo && app.labDraft.backend != .gguf {
                    Button { app.discoverLabModels() } label: {
                        Label(tr("发现模型", "Find models"), systemImage: "magnifyingglass")
                    }.disabled(app.labDraft.endpointError != nil)
                }
            }
            hint
            if app.labDraft.backend != .demo {
                HStack {
                    TextField(placeholder, text: $name).onSubmit(add)
                    if app.labDraft.backend == .mlx || app.labDraft.backend == .gguf {
                        Button { browse() } label: {
                            Label(app.labDraft.backend == .gguf ? tr("选取文件", "Choose file") : tr("选取目录", "Choose folder"), systemImage: "folder")
                        }
                    }
                    Button(tr("添加", "Add"), action: add).disabled(name.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
            if !app.labDiscovered.isEmpty {
                HStack {
                    Menu(tr("已发现 \(app.labDiscovered.count) 个模型", "Found \(app.labDiscovered.count) models")) {
                        ForEach(app.labDiscovered, id: \.self) { model in
                            Button(model) { app.labDraft.add(model) }
                                .disabled(app.labDraft.models.contains(model))
                        }
                    }.fixedSize()
                    Button(tr("全部添加", "Add all")) { for model in app.labDiscovered { app.labDraft.add(model) } }
                }
            }
            queue
            Toggle(tr("自动加入同系列量化版本", "Include matching quantizations"), isOn: $app.labDraft.sweep)
                .help(tr("搜索本机已经存在的量化版本，不下载或转换权重。", "Find existing local quantizations without downloading or converting weights."))
            if app.labDraft.sweep {
                Text(tr("按名称匹配同系列同规模的已有模型。来源和模板可能不同，结果仅供配置选型。", "Match existing models by name and size. Sources and templates may differ. Use results as a guide."))
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        .textFieldStyle(.roundedBorder)
    }

    private var placeholder: String {
        switch app.labDraft.backend {
        case .mlx: return tr("MLX-LM 模型目录的绝对路径", "Absolute MLX-LM model directory")
        case .gguf: return tr("GGUF 文件的绝对路径", "Absolute GGUF file path")
        case .ollama: return tr("例如 qwen3:8b", "e.g. qwen3:8b")
        default: return tr("已安装的模型 ID", "Installed model ID")
        }
    }

    @ViewBuilder private var hint: some View {
        if app.labDraft.backend == .demo {
            HStack {
                Label(tr("合成回放 · 仅用于体验流程，不代表本机性能。", "Synthetic replay · Results do not reflect this Mac."), systemImage: "info.circle")
                    .foregroundStyle(.orange)
                Spacer()
                Button(tr("重置示例", "Reset demo")) { app.labDraft = LabDraft() }
            }
        } else if app.labDraft.backend.endpoint != nil {
            Text(tr("只连接本机回环地址。请确认所选服务不会转发题目，并已加载所需模型。", "Only local loopback services are supported. Ensure the model is loaded and prompts are not forwarded."))
                .foregroundStyle(.secondary)
        } else if app.labDraft.backend == .gguf {
            Text(tr("通过本地 llama-server 运行。分片模型请选择第一个分片。", "Uses local llama-server. Select the first shard for split models.")).foregroundStyle(.secondary)
        } else {
            Text(tr("每个模型启动前分别检查内存。大上下文建议先用经典测试校准。", "Memory is checked before each model. Use Classic to calibrate large contexts first.")).foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private var queue: some View {
        let models = app.labDraft.models
        if !models.isEmpty {
            VStack(spacing: 6) {
                ForEach(models.indices, id: \.self) { i in
                    HStack {
                        Text("\(i + 1)").font(.caption.monospacedDigit().bold())
                            .foregroundStyle(.teal).frame(width: 24)
                        Image(systemName: "line.3.horizontal").foregroundStyle(.secondary)
                            .draggable(models[i])
                            .help(tr("拖动到其他模型上方排序", "Drag before another model to reorder"))
                        Text(models[i]).lineLimit(1).truncationMode(.middle).help(models[i])
                        Spacer()
                        Button { app.readModelDetails(models[i]) } label: {
                            Label(tr("模型详情", "Model details"), systemImage: "info.circle")
                        }.disabled(app.labDraft.endpointError != nil)
                        FavoriteButton(name: models[i])
                        Button { app.labDraft.models.swapAt(i, i - 1) } label: {
                            Label(tr("上移", "Move up"), systemImage: "chevron.up")
                        }.disabled(i == 0)
                        Button { app.labDraft.models.swapAt(i, i + 1) } label: {
                            Label(tr("下移", "Move down"), systemImage: "chevron.down")
                        }.disabled(i == models.count - 1)
                        Button { app.labDraft.models.remove(at: i) } label: {
                            Label(tr("从队列移除", "Remove from queue"), systemImage: "minus.circle")
                        }
                    }
                    .dropDestination(for: String.self) { names, _ in
                        guard let name = names.first, models.contains(name) else { return false }
                        app.labDraft.move(name, before: models[i])
                        return true
                    }
                    .buttonStyle(.borderless).labelStyle(.iconOnly)
                    .padding(8).background(.teal.opacity(0.065), in: RoundedRectangle(cornerRadius: 7))
                }
            }
        }
    }

    private func add() {
        app.labDraft.add(name)
        name = ""
    }

    private func browse() {
        let panel = NSOpenPanel()
        let files = app.labDraft.backend == .gguf
        panel.canChooseDirectories = !files
        panel.canChooseFiles = files
        panel.allowsMultipleSelection = true
        if files, let format = UTType(filenameExtension: "gguf") { panel.allowedContentTypes = [format] }
        guard panel.runModal() == .OK else { return }
        for url in panel.urls { app.labDraft.add(url.path) }
    }
}

@MainActor
private struct LabSuites: View {
    @EnvironmentObject var app: Workspace
    @State private var group = 0

    private var suiteList: [LabSuite] {
        switch group {
        case 1: return [.performance, .prefill, .decode, .startup, .soak, .resident, .stress, .mixed]
        case 2: return [.math, .logic, .code, .bilingual, .consistency, .contamination, .hallucination,
                         .engineering, .instruction, .structured, .memory, .tools, .agent]
        case 3: return [.vision, .audio, .video, .chart, .table, .document, .long, .rag, .embedding, .reranker, .custom]
        case 4: return LabSuite.allCases.filter { app.labDraft.suites.contains($0) }
        default: return LabSuite.allCases
        }
    }

    private var categories: some View {
        HStack {
            Picker(tr("评测分类", "Suite category"), selection: $group) {
                Text(tr("全部", "All")).tag(0)
                Text(tr("性能", "Speed")).tag(1)
                Text(tr("能力", "Skills")).tag(2)
                Text(tr("多模态与检索", "Media and retrieval")).tag(3)
                Text(tr("已选", "Selected")).tag(4)
            }.labelsHidden().pickerStyle(.segmented)
            Button(tr("清空", "Clear")) {
                group = 0
                app.labDraft.suites = []
            }
        }
    }

    var body: some View {
        Panel(tr("评测内容", "Suites"), icon: "checklist") {
            categories
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 172), spacing: 10)], spacing: 10) {
                ForEach(suiteList) { suite in
                    let supported = app.labDraft.backend.supports(suite)
                    let selected = app.labDraft.suites.contains(suite)
                    Button {
                        if selected { app.labDraft.suites.remove(suite) }
                        else { app.labDraft.suites.insert(suite) }
                    } label: {
                        VStack(alignment: .leading, spacing: 5) {
                            HStack {
                                Text(suite.title).font(.headline)
                                Spacer()
                                Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                                    .foregroundStyle(selected ? Color.teal : Color.secondary)
                            }
                            Text(supported ? detail(suite) : tr("此入口不支持", "Unsupported backend"))
                                .foregroundStyle(.secondary).font(.caption)
                        }.padding(11)
                            .background(selected ? Color.teal.opacity(0.10) : Color.secondary.opacity(0.055),
                                        in: RoundedRectangle(cornerRadius: 9))
                            .overlay(RoundedRectangle(cornerRadius: 9)
                                .stroke(selected ? Color.teal.opacity(0.45) : Color.clear))
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain).disabled(!supported).accessibilityValue(selected ? tr("已选", "Selected") : tr("未选", "Unselected"))
                }
            }
            QuestionControls()
            if app.labDraft.concurrent {
                Stepper(tr("并发请求数　\(app.labDraft.concurrency)　·　用于压力与混合负载测试", "\(app.labDraft.concurrency) concurrent requests · Stress and mixed load"),
                        value: $app.labDraft.concurrency, in: 1...16)
            }
            if app.labDraft.suites.contains(.custom) { custom }
        }
    }

    private var custom: some View {
        VStack(alignment: .leading, spacing: 9) {
            Picker(tr("题库格式", "Dataset format"), selection: $app.labDraft.experiments.format) {
                ForEach(LabExperiments.formats, id: \.self) { name in Text(name.uppercased()).tag(name) }
            }.fixedSize()
            HStack {
                TextField(tr("本地题库文件", "Local dataset"), text: $app.labDraft.dataset).textFieldStyle(.roundedBorder)
                Button(tr("选取题集", "Choose file")) {
                    let panel = NSOpenPanel()
                    if panel.runModal() == .OK, let url = panel.url { app.labDraft.dataset = url.path }
                }
            }
            if app.labDraft.experiments.format == "jsonl" {
                Text(tr("每行一个 JSON 对象。可选 exact、contains、any_of、json 或 number 评分。", "One JSON object per line. Grading options include exact, contains, any_of, json and number."))
                    .font(.caption).foregroundStyle(.secondary)
                Text(verbatim: #"{"id":"one","prompt":"2+2?","expected":"4","rubric":"exact"}"#)
                    .font(.caption.monospaced()).textSelection(.enabled)
            } else {
                Text(tr("请使用已获授权并下载到本机的题库。不会自动下载。", "Use authorized datasets saved on this Mac. Files are never downloaded automatically."))
                    .font(.caption).foregroundStyle(.secondary)
            }
            if LabExperiments.sandboxFormats.contains(app.labDraft.experiments.format) {
                TextField(tr("隔离判题镜像（本机 @sha256 摘要）", "Isolated judge image (local @sha256 digest)"), text: $app.labDraft.experiments.judgeImage)
                    .textFieldStyle(.roundedBorder)
                Text(tr("仅用本机已有 Docker 镜像。执行生成代码仍有风险。", "Uses a local Docker image only. Executing generated code still carries risks."))
                    .font(.caption).foregroundStyle(.orange)
            }
        }
    }

    private func detail(_ suite: LabSuite) -> String {
        switch suite {
        case .prefill: return tr("长输入与首段延迟", "Long input and first response")
        case .decode: return tr("连续生成速度", "Sustained token generation")
        case .mixed: return tr("长短请求交替", "Mixed request lengths")
        case .resident: return tr("至少两个服务模型", "Two or more served models")
        case .bilingual: return tr("跨语言理解", "Cross-language comprehension")
        case .contamination: return tr("题目记忆线索", "Signs of memorization")
        case .consistency: return tr("变体间的一致性", "Agreement across variants")
        case .engineering: return tr("软件工程判断", "Software engineering")
        case .document: return tr("从资料中提取信息", "Document extraction")
        case .table: return tr("读表与计算", "Tabular reasoning")
        case .chart: return tr("视觉图表问答", "Visual chart questions")
        case .rag: return tr("基于提供的证据回答", "Grounded answers")
        case .audio: return tr("音频问答", "Audio questions")
        case .video: return tr("视频问答", "Video questions")
        case .performance: return tr("首段等待与生成速度", "TTFT and generation speed")
        case .math: return tr("数值与计算", "Arithmetic")
        case .logic: return tr("条件与推理", "Deductive reasoning")
        case .code: return tr("代码阅读，不执行生成代码", "Code reading only")
        case .long: return tr("多目标与跨段检索", "Multi-needle and multi-hop")
        case .vision: return tr("本地图像问答", "Local visual questions")
        case .tools: return tr("调用名称与参数", "Tool names and arguments")
        case .agent: return tr("受控工具与多轮对话", "Tools and multi-turn tasks")
        case .custom: return tr("本地基准题库", "Local benchmark file")
        case .startup: return tr("冷启动与热启动", "Cold and warm starts")
        case .soak: return tr("速度变化与长时间运行", "Sustained performance")
        case .memory: return tr("多轮事实回忆", "Multi-turn recall")
        case .instruction: return tr("约束与指令", "Constraint following")
        case .structured: return tr("字段与类型", "Fields and types")
        case .hallucination: return tr("识别缺失信息", "Identify missing facts")
        case .embedding: return tr("向量相似度", "Vector similarity")
        case .reranker: return tr("相关文档排序", "Rank relevant documents")
        case .stress: return tr("并发响应与总吞吐", "Latency and throughput")
        }
    }
}

@MainActor
private struct LabOptions: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        Panel(tr("性能与采样", "Performance & sampling"), icon: "slider.horizontal.3") {
            HStack(spacing: 32) {
                Stepper(tr("重复　\(app.labDraft.repeats) 次", "Repeats \(app.labDraft.repeats)"), value: $app.labDraft.repeats, in: 1...100)
                Stepper(tr("预热　\(app.labDraft.warmup) 次", "Warmups \(app.labDraft.warmup)"), value: $app.labDraft.warmup, in: 0...5)
            }
            HStack(spacing: 16) {
                input(tr("上下文", "Context"), value: $app.labDraft.context)
                input(tr("目标输入 token", "Target input tokens"), value: $app.labDraft.inputTokens)
                input(tr("输出上限 token", "Max output tokens"), value: $app.labDraft.outputTokens)
                input(tr("种子", "Seed"), value: $app.labDraft.seed)
                input(tr("超时（秒）", "Timeout (s)"), value: $app.labDraft.timeout)
            }
            Text(tr("扫描上下文时按各档长度调整目标输入。实际 token 数以服务返回为准。", "Context sweeps adjust target input to each window. Actual token counts come from the service."))
                .font(.caption).foregroundStyle(.secondary)
            Text(tr("多次重复可查看均值与 95% 置信区间。长文检索的输出上限为 256 token。", "Repeat runs for means and 95% confidence intervals. Long-context output is limited to 256 tokens."))
                .font(.caption).foregroundStyle(.secondary)
        }
    }

    private func input(_ title: String, value: Binding<Int>) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).foregroundStyle(.secondary)
            TextField(title, value: value, format: .number.grouping(.never))
                .textFieldStyle(.roundedBorder).monospacedDigit()
        }
    }
}
