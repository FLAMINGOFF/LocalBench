import BenchCore
import SwiftUI

@MainActor
struct LabTuningPanel: View {
    @EnvironmentObject private var app: Workspace
    @State private var expanded = false

    var body: some View {
        Panel(tr("题目筛选与生成", "Task filters and generation"), icon: "slider.horizontal.2.square") {
            HStack(spacing: 18) {
                Picker(tr("题目语言", "Task language"), selection: $app.labDraft.tuning.taskLanguage) {
                    Text(tr("全部", "All")).tag("all")
                    Text("中文").tag("zh")
                    Text("English").tag("en")
                    if app.labDraft.suites == [.custom] {
                        Text("日本語").tag("ja")
                        Text("한국어").tag("ko")
                    }
                }
                .onChange(of: app.labDraft.suites) { selected in
                    if selected != [.custom] && ["ja", "ko"].contains(app.labDraft.tuning.taskLanguage) {
                        app.labDraft.tuning.taskLanguage = "all"
                    }
                }
                Picker(tr("难度", "Difficulty"), selection: $app.labDraft.tuning.difficulty) {
                    Text(tr("全部", "All")).tag("all")
                    Text(tr("简单", "Easy")).tag("easy")
                    Text(tr("中等", "Medium")).tag("medium")
                    Text(tr("困难", "Hard")).tag("hard")
                }
            }
            Text(tr("筛选仅适用于有对应标签的题目。", "Filters apply to tasks with matching labels."))
                .font(.caption).foregroundStyle(.secondary)
            Toggle(tr("运行时显示模型输出", "Show live model output"), isOn: $app.labDraft.tuning.preview)
            if app.labDraft.tuning.preview {
                Text(tr("仅显示运行时可见的输出片段，可能包含题目内容。请注意屏幕隐私。",
                        "Visible response fragments may include task content. Check screen privacy before running."))
                    .font(.caption).foregroundStyle(.orange)
            }
            DisclosureGroup(tr("采样、批量与模型评委", "Sampling, batches and model judge"), isExpanded: $expanded) {
                VStack(alignment: .leading, spacing: 12) {
                    sampling
                    HStack {
                        Text(tr("批量大小", "Batch sizes"))
                        TextField("1,2,4,8", text: $app.labDraft.tuning.batches)
                        Button(tr("恢复默认值", "Reset defaults")) { app.labDraft.tuning = LabTuning() }
                    }
                    judge
                }.padding(.top, 12).textFieldStyle(.roundedBorder)
            }
        }.onAppear {
            let options = app.labDraft.tuning
            expanded = options.judge || options.think || options.temperature != 0 || options.topP != 1
                || options.topK != 0 || !options.batches.isEmpty
        }
    }

    private var sampling: some View {
        VStack(alignment: .leading) {
            HStack(spacing: 12) {
                Text(tr("温度", "Temperature"))
                TextField("0–2", value: $app.labDraft.tuning.temperature, format: .number)
                Text("Top P")
                TextField("0 < p ≤ 1", value: $app.labDraft.tuning.topP, format: .number)
                Text("Top K")
                TextField("0–1000", value: $app.labDraft.tuning.topK, format: .number.grouping(.never))
                Toggle(tr("开启思考", "Thinking"), isOn: $app.labDraft.tuning.think)
            }
            Text(tr("温度 0–2，Top P 大于 0 且不超过 1，Top K 0–1000。不同入口对采样和思考的支持可能不同。",
                    "Temperature 0–2, Top P above 0 up to 1, Top K 0–1000. Backend support for these options varies."))
                .font(.caption).foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private var judge: some View {
        Toggle(tr("由本机模型辅助评分", "Use a local model judge"), isOn: $app.labDraft.tuning.judge)
        if app.labDraft.tuning.judge {
            TextField(tr("评委模型名称", "Judge model ID"), text: $app.labDraft.tuning.judgeModel)
            TextField(tr("本机评委服务地址", "Local judge URL"), text: $app.labDraft.tuning.judgeURL)
            AdditionalJudges()
            Text(tr("题目和作答将发送至指定的本机服务。请确认服务不会转发内容。模型评分仅作参考。",
                    "Questions and responses go to this local service. Check that it does not forward them. Judge scores are advisory."))
                .font(.caption).foregroundStyle(.orange)
        }
    }
}

@MainActor
struct LabPlanSummary: View {
    let plan: LabPlan

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Label(tr("运行预览", "Run preview"), systemImage: "checkmark.circle.fill")
                    .foregroundStyle(.teal).font(.headline)
                Spacer()
                Text(tr("模型 ", "Models ") + String(plan.models))
                Text(tr("结果行 ", "Rows ") + String(plan.rows))
            }
            HStack {
                Metric(tr("总轮数", "Rounds"), String(plan.rounds))
                Metric(tr("题量", "Cases"), String(plan.cases))
                Metric(tr("请求数", "Requests"), String(plan.requests))
                if plan.soakSeconds > 0 {
                    Metric(tr("持续测试", "Endurance"), duration(Double(plan.soakSeconds)))
                }
                Metric(tr("预计总耗时", "Estimated time"), plan.estimatedSeconds.map(duration) ?? tr("待实测", "Unknown"))
            }
            if !plan.warnings.isEmpty {
                ScrollView {
                    Text(plan.warnings.joined(separator: "\n"))
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .font(.caption).foregroundStyle(.orange).textSelection(.enabled)
                }.frame(maxHeight: 65)
            }
        }.padding(.horizontal, 18).padding(.vertical, 12).background(Color.teal.opacity(0.065))
    }
}

@MainActor
struct LabModelDetails: View {
    let info: LabModelInfo
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Label(tr("模型详情", "Model details"), systemImage: "shippingbox")
                .font(.title2.bold())
            Text(info.model).font(.headline).textSelection(.enabled)
            Text(labBackend(info.backend)).foregroundStyle(.secondary)
            ScrollView {
                VStack(alignment: .leading, spacing: 10) {
                    ForEach(info.fields.keys.sorted(), id: \.self) { key in
                        Divider()
                        LabeledContent(fieldLabel(key)) {
                            Text(verbatim: info.fields[key] ?? "—").textSelection(.enabled)
                                .multilineTextAlignment(.trailing).lineLimit(6)
                        }
                    }
                    if info.fields.isEmpty {
                        Text(tr("此入口未提供更多元数据。", "This backend provided no further metadata."))
                            .foregroundStyle(.secondary)
                    }
                }
            }
            HStack {
                Spacer()
                Button(tr("完成", "Done")) { dismiss() }.keyboardShortcut(.defaultAction)
            }
        }.padding(24).frame(width: 580, height: 440)
    }

    private func fieldLabel(_ key: String) -> String {
        switch key {
        case "architecture": return tr("架构", "Architecture")
        case "parameters": return tr("参数量", "Parameters")
        case "quantization": return tr("量化", "Quantization")
        case "size", "size_bytes", "bytes", "weights": return tr("文件大小", "File size")
        case "context", "context_length", "max_context": return tr("上下文长度", "Context length")
        case "expert_count": return tr("专家数", "Experts")
        case "expert_used_count": return tr("激活专家数", "Active experts")
        case "block_count": return tr("层数", "Layers")
        case "attention.head_count": return tr("注意力头数", "Attention heads")
        case "attention.head_count_kv": return tr("KV 头数", "KV heads")
        case "embedding_length": return tr("嵌入维度", "Embedding size")
        case "family": return tr("系列", "Family")
        default: return key
        }
    }
}
