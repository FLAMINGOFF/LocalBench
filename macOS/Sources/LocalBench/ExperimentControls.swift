import AppKit
import BenchCore
import SwiftUI

@MainActor
struct FavoriteButton: View {
    @EnvironmentObject var app: Workspace
    let name: String

    var body: some View {
        let selected = app.library.favorites.contains {
            $0.model == name && $0.backend == app.labDraft.backend && $0.endpoint == app.labDraft.endpoint
        }
        Button { app.favorite(name) } label: {
            Label(selected ? tr("取消收藏", "Remove favorite") : tr("收藏模型", "Favorite model"), systemImage: selected ? "star.fill" : "star")
                .foregroundStyle(selected ? Color.orange : Color.secondary)
        }.disabled(app.labDraft.endpointError != nil)
    }
}

@MainActor
struct QuestionControls: View {
    @EnvironmentObject var app: Workspace

    private var mode: Binding<Int> {
        Binding(get: {
            guard let n = app.labDraft.experiments.limit else { return -1 }
            return n == 0 ? 0 : 1
        }, set: { app.labDraft.experiments.limit = $0 < 0 ? nil : ($0 == 0 ? 0 : 10) })
    }

    var body: some View {
        HStack {
            Picker(tr("题量", "Questions"), selection: mode) {
                Text(tr("快速", "Quick")).tag(-1)
                Text(tr("完整题库", "Full bank")).tag(0)
                Text(tr("指定题数", "Set count")).tag(1)
            }.fixedSize()
            if mode.wrappedValue == 1 {
                TextField(tr("每套题数", "Questions per suite"), value: Binding(
                    get: { app.labDraft.experiments.limit ?? 10 },
                    set: { app.labDraft.experiments.limit = max(1, min(100000, $0)) }
                ), format: .number.grouping(.never)).frame(width: 85)
            }
            Spacer()
            if app.labDraft.suites.contains(.soak) {
                Text(tr("持续时间（秒）", "Duration (seconds)"))
                TextField(tr("秒", "s"), value: $app.labDraft.experiments.duration,
                          format: .number.grouping(.never)).frame(width: 85)
            }
        }.textFieldStyle(.roundedBorder)
    }
}

@MainActor
struct ExperimentControls: View {
    @EnvironmentObject var app: Workspace

    var body: some View {
        Panel(tr("参数扫描与框架对照", "Parameter sweeps & runtime comparison"), icon: "chart.xyaxis.line") {
            Text(tr("留空时使用上方单一设置。每项最多 16 个值，多个维度会组合运行。", "Leave blank to keep the values above. Up to 16 values per dimension. All combinations will run."))
                .font(.caption).foregroundStyle(.secondary)
            HStack {
                Text(tr("上下文长度", "Context lengths"))
                TextField("2048,4096,8192", text: $app.labDraft.experiments.contexts)
                if app.labDraft.suites.contains(.stress) {
                    Text(tr("并发数", "Concurrency"))
                    TextField("1,2,4,8", text: $app.labDraft.experiments.concurrencies)
                }
            }
            if app.labDraft.backend == .gguf || app.labDraft.backend == .demo { cache }
            if app.labDraft.backend != .demo { peers }
        }
        .textFieldStyle(.roundedBorder)
    }

    private var cache: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 18) {
                Text(tr("KV 缓存", "KV cache"))
                ForEach(LabExperiments.caches, id: \.self) { key in
                    Toggle(key, isOn: Binding(get: { app.labDraft.experiments.kvTypes.contains(key) },
                                              set: { selected in
                        if selected { app.labDraft.experiments.kvTypes.insert(key) }
                        else { app.labDraft.experiments.kvTypes.remove(key) }
                    }))
                }
            }
            if app.labDraft.backend == .demo {
                Toggle(tr("对比启用和关闭推测解码", "Compare with and without speculative decoding"), isOn: Binding(
                    get: { !app.labDraft.experiments.draft.isEmpty },
                    set: { app.labDraft.experiments.draft = $0 ? "demo:small" : "" }
                ))
            } else {
                HStack {
                    TextField(tr("推测解码的可选草稿模型路径", "Optional draft model path"), text: $app.labDraft.experiments.draft)
                    Button(tr("选择 GGUF", "Choose GGUF")) {
                        let panel = NSOpenPanel()
                        if panel.runModal() == .OK, let url = panel.url {
                            app.labDraft.experiments.draft = url.path
                        }
                    }
                }
                Text(tr("选择兼容的草稿模型后，会同时测试关闭推测解码的基线。", "Select a compatible draft model to compare with a baseline run."))
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    private var peers: some View {
        VStack(alignment: .leading, spacing: 10) {
            Divider()
            Toggle(tr("自动寻找同系列模型并跨框架评测", "Find matching models and compare across runtimes"), isOn: $app.labDraft.experiments.autoRuntime)
            Text(tr("开启后会向匹配的本机服务发送所选测试题目。名称匹配无法证明权重和模板一致。", "This sends the selected prompts to matching local services. Similar names do not guarantee matching weights or templates."))
                .font(.caption).foregroundStyle(.secondary)
            ForEach($app.labDraft.experiments.peers) { $entry in
                VStack(alignment: .leading) {
                    HStack {
                        Text(entry.backend.title).bold()
                        TextField(tr("模型名称或本机绝对路径", "Model name or absolute path"), text: $entry.model)
                        Button(tr("移除", "Remove")) {
                            let id = entry.id
                            app.labDraft.experiments.peers.removeAll { $0.id == id }
                        }
                    }
                    if entry.backend.endpoint != nil {
                        TextField(tr("本机 API 地址", "Local API URL"), text: $entry.endpoint)
                    }
                }
            }
            Menu(tr("手动添加对照框架", "Add a runtime manually")) {
                ForEach(LabBackend.allCases.filter { $0 != .demo && $0 != app.labDraft.backend }) { source in
                    Button(source.title) { app.labDraft.experiments.peers.append(LabPeer(backend: source)) }
                }
            }.fixedSize()
        }
    }
}
