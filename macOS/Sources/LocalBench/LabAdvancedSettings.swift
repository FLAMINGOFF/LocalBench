import BenchCore
import SwiftUI

@MainActor
struct AdditionalJudges: View {
    @EnvironmentObject private var app: Workspace

    var body: some View {
        ForEach($app.labDraft.advanced.judges) { $peer in
            HStack {
                TextField(tr("评委模型名称", "Judge model ID"), text: $peer.model)
                TextField(tr("本机评委服务地址", "Local judge URL"), text: $peer.endpoint)
                Button(tr("移除", "Remove")) {
                    let identity = peer.id
                    app.labDraft.advanced.judges.removeAll { $0.id == identity }
                }
            }
        }
        Button(tr("添加其他评委", "Add another judge")) {
            app.labDraft.advanced.judges.append(LabPeer(backend: .openai))
        }.disabled(app.labDraft.advanced.judges.count >= 4)
    }
}

@MainActor
struct LabAdvancedSettings: View {
    @EnvironmentObject private var app: Workspace

    var body: some View {
        Panel(tr("长度扫描与复核", "Length sweeps and review"), icon: "ruler") {
            HStack {
                Text(tr("输入长度", "Input sizes"))
                TextField("256,512,1024", text: $app.labDraft.advanced.inputSizes)
                Text(tr("输出长度", "Output sizes"))
                TextField("32,64,128", text: $app.labDraft.advanced.outputSizes)
            }.textFieldStyle(.roundedBorder)
            Stepper("Pass@k  ·  " + (app.labDraft.advanced.passK == 0 ? tr("关闭", "Off") : "k = \(app.labDraft.advanced.passK)"),
                    value: $app.labDraft.advanced.passK, in: 0...max(1, app.labDraft.repeats))
                .onChange(of: app.labDraft.repeats) { count in
                    if app.labDraft.advanced.passK > count { app.labDraft.advanced.passK = max(1, count) }
                }
            Text(tr("多次作答中至少一次通过的概率。k 不能超过重复次数。",
                    "Estimates the probability of at least one pass in k attempts. k cannot exceed repetitions."))
                .font(.caption).foregroundStyle(.secondary)
            if app.labDraft.backend != .demo { LabPowerControls() }
            Toggle(tr("仅本次保留题目和回答供本地复核", "Retain prompts and answers locally for this run"),
                   isOn: $app.retainCases)
            if app.retainCases {
                Text(tr("可能保留私密内容。授权只用于本次运行，不随预设保存。",
                        "Stored text may be sensitive. Consent applies to this run only and is never saved with a preset."))
                    .font(.callout).foregroundStyle(.orange)
            }
        }
    }
}


@MainActor
private struct LabPowerControls: View {
    @EnvironmentObject private var app: Workspace

    private var available: [LabHistory] {
        app.labHistory.filter { !$0.synthetic && $0.backend == app.labDraft.backend.rawValue && $0.status == "complete" }
    }

    var body: some View {
        Picker(tr("供电条件", "Power source"), selection: $app.labDraft.advanced.powerSource) {
            Text(tr("仅记录", "Observe")).tag("auto")
            Text(tr("接电", "AC")).tag("ac")
            Text(tr("电池", "Battery")).tag("battery")
        }.pickerStyle(.segmented)
        if app.labDraft.backend.endpoint == nil {
            Picker(tr("供电对照", "Power comparison"), selection: $app.labDraft.advanced.powerPair) {
                Text(tr("无", "None")).tag("")
                ForEach(available) { item in
                    Text(String(item.created.prefix(16)) + " · " + item.models.prefix(2).joined(separator: ", "))
                        .tag(item.run)
                }
            }.onAppear { app.refreshLabHistory() }
            Text(tr("仅对比同一设备和模型在不同供电状态下的匹配请求。", "Compares matched requests on the same device and model under opposite power states."))
                .font(.caption).foregroundStyle(.secondary)
        }
    }
}
