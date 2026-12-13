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
                }.padding(22)
            }
            Divider()
            HStack(spacing: 14) {
                if let error = draft.issue {
                    Label(error, systemImage: "exclamationmark.circle").foregroundStyle(.orange)
                } else {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("\(draft.models.count) 个模型 · \(draft.suites.count) 套评测 · 重复 \(draft.repeats) 次")
                            .font(.headline)
                        Text(draft.sweep ? "执行时查找已有量化版本，实际模型数以结果为准。" : "模型按队列顺序依次执行。")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }
                Spacer()
                Button { app.startLab() } label: {
                    Label(draft.backend == .demo ? "运行合成示例" : "开始评测", systemImage: "play.fill")
                }
                .buttonStyle(.borderedProminent).controlSize(.large).disabled(draft.issue != nil)
            }.padding()
        }.disabled(app.busy)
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
        Panel("模型队列", icon: "square.stack.3d.up") {
            HStack {
                Picker("入口", selection: backend) {
                    ForEach(LabBackend.allCases) { source in Text(source.title).tag(source) }
                }.fixedSize()
                if app.labDraft.backend.endpoint != nil {
                    TextField("本机 API 地址", text: $app.labDraft.endpoint)
                        .onChange(of: app.labDraft.endpoint) { _ in app.labDiscovered = [] }
                } else {
                    Spacer()
                }
                if app.labDraft.backend != .demo && app.labDraft.backend != .gguf {
                    Button { app.discoverLabModels() } label: {
                        Label("发现模型", systemImage: "magnifyingglass")
                    }.disabled(app.labDraft.endpointError != nil)
                }
            }
            hint
            if app.labDraft.backend != .demo {
                HStack {
                    TextField(placeholder, text: $name).onSubmit(add)
                    if app.labDraft.backend == .mlx || app.labDraft.backend == .gguf {
                        Button { browse() } label: {
                            Label(app.labDraft.backend == .gguf ? "选取文件" : "选取目录", systemImage: "folder")
                        }
                    }
                    Button("添加", action: add).disabled(name.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
            if !app.labDiscovered.isEmpty {
                HStack {
                    Menu("已发现 \(app.labDiscovered.count) 个模型") {
                        ForEach(app.labDiscovered, id: \.self) { model in
                            Button(model) { app.labDraft.add(model) }
                                .disabled(app.labDraft.models.contains(model))
                        }
                    }.fixedSize()
                    Button("全部添加") { for model in app.labDiscovered { app.labDraft.add(model) } }
                }
            }
            queue
            Toggle("自动加入同系列量化版本", isOn: $app.labDraft.sweep)
                .help("搜索本机已经存在的量化版本，不下载或转换权重。")
            if app.labDraft.sweep {
                Text("按名称匹配同系列同规模的已有模型。来源和模板可能不同，结果仅供配置选型。")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        .textFieldStyle(.roundedBorder)
    }

    private var placeholder: String {
        switch app.labDraft.backend {
        case .mlx: return "MLX-LM 模型目录的绝对路径"
        case .gguf: return "GGUF 文件的绝对路径"
        case .ollama: return "例如 qwen3:8b"
        default: return "已安装的模型 ID"
        }
    }

    @ViewBuilder private var hint: some View {
        if app.labDraft.backend == .demo {
            HStack {
                Label("合成回放 · 仅用于体验流程，不代表本机性能。", systemImage: "info.circle")
                    .foregroundStyle(.orange)
                Spacer()
                Button("重置示例") { app.labDraft = LabDraft() }
            }
        } else if app.labDraft.backend.endpoint != nil {
            Text("只连接本机回环地址。请确认所选服务不会转发题目，并已加载所需模型。")
                .foregroundStyle(.secondary)
        } else if app.labDraft.backend == .gguf {
            Text("通过本地 llama-server 运行。分片模型请选择第一个分片。").foregroundStyle(.secondary)
        } else {
            Text("每个模型启动前分别检查内存。大上下文建议先用经典测试校准。").foregroundStyle(.secondary)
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
                        Text(models[i]).lineLimit(1).truncationMode(.middle).help(models[i])
                        Spacer()
                        Button { app.labDraft.models.swapAt(i, i - 1) } label: {
                            Label("上移", systemImage: "chevron.up")
                        }.disabled(i == 0)
                        Button { app.labDraft.models.swapAt(i, i + 1) } label: {
                            Label("下移", systemImage: "chevron.down")
                        }.disabled(i == models.count - 1)
                        Button { app.labDraft.models.remove(at: i) } label: {
                            Label("从队列移除", systemImage: "minus.circle")
                        }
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

    var body: some View {
        Panel("评测内容", icon: "checklist") {
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 172), spacing: 10)], spacing: 10) {
                ForEach(LabSuite.allCases) { suite in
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
                            Text(supported ? detail(suite) : "此入口不支持")
                                .foregroundStyle(.secondary).font(.caption)
                        }.padding(11)
                            .background(selected ? Color.teal.opacity(0.10) : Color.secondary.opacity(0.055),
                                        in: RoundedRectangle(cornerRadius: 9))
                            .overlay(RoundedRectangle(cornerRadius: 9)
                                .stroke(selected ? Color.teal.opacity(0.45) : Color.clear))
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain).disabled(!supported).accessibilityValue(selected ? "已选" : "未选")
                }
            }
            if app.labDraft.suites.contains(.stress) {
                Stepper("并发请求数　\(app.labDraft.concurrency)　·　仅影响压力测试",
                        value: $app.labDraft.concurrency, in: 1...16)
            }
            if app.labDraft.suites.contains(.custom) { custom }
        }
    }

    private var custom: some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack {
                TextField("本地 JSONL 文件", text: $app.labDraft.dataset).textFieldStyle(.roundedBorder)
                Button("选取题集") {
                    let panel = NSOpenPanel()
                    if let type = UTType(filenameExtension: "jsonl") { panel.allowedContentTypes = [type] }
                    if panel.runModal() == .OK, let url = panel.url { app.labDraft.dataset = url.path }
                }
            }
            Text("每行一个 JSON 对象。可选 exact、contains、any_of、json 或 number 评分。")
                .font(.caption).foregroundStyle(.secondary)
            Text(verbatim: #"{"id":"one","prompt":"2+2?","expected":"4","rubric":"exact"}"#)
                .font(.caption.monospaced()).textSelection(.enabled)
        }
    }

    private func detail(_ suite: LabSuite) -> String {
        switch suite {
        case .performance: return "首段等待与生成速度"
        case .math: return "数值与计算"
        case .logic: return "条件与推理"
        case .code: return "代码阅读，不执行生成代码"
        case .long: return "多目标与跨段检索"
        case .vision: return "本地图像问答"
        case .tools: return "调用名称与参数"
        case .agent: return "受控工具与多轮对话"
        case .custom: return "本地 JSONL 文件"
        case .stress: return "并发响应与总吞吐"
        }
    }
}

@MainActor
private struct LabOptions: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        Panel("性能与采样", icon: "slider.horizontal.3") {
            HStack(spacing: 32) {
                Stepper("重复　\(app.labDraft.repeats) 次", value: $app.labDraft.repeats, in: 1...100)
                Stepper("预热　\(app.labDraft.warmup) 次", value: $app.labDraft.warmup, in: 0...5)
            }
            HStack(spacing: 16) {
                input("上下文", value: $app.labDraft.context)
                input("目标输入 token", value: $app.labDraft.inputTokens)
                input("输出上限 token", value: $app.labDraft.outputTokens)
                input("种子", value: $app.labDraft.seed)
                input("超时（秒）", value: $app.labDraft.timeout)
            }
            Text("预热和目标输入仅用于性能与压力测试。实际 token 数以服务返回为准。")
                .font(.caption).foregroundStyle(.secondary)
            Text("多次重复可查看均值与 95% 置信区间。长文检索的输出上限为 256 token。")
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
