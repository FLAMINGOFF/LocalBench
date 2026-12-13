import BenchCore
import SwiftUI

@MainActor
struct AdvicePanel: View {
    @EnvironmentObject var app: Workspace
    let data: Insights
    @State private var need = "chat"
    @State private var context = 8192
    @State private var cost = ""

    private func purpose(_ key: String) -> String {
        switch key {
        case "chat": return tr("日常对话", "Chat")
        case "writing": return tr("写作", "Writing")
        case "coding": return tr("编程", "Coding")
        case "reasoning": return tr("推理", "Reasoning")
        case "long": return tr("长文", "Long documents")
        case "vision": return tr("视觉", "Vision")
        case "agent": return tr("工具调用", "Agent & tools")
        default: return "RAG"
        }
    }

    private func update() {
        app.perform {
            var args = ["insights", "--language", app.language, "--context", String(context), "--need", need]
            let input = cost.trimmingCharacters(in: .whitespaces)
            if !input.isEmpty {
                guard let amount = Double(input), amount > 0, amount <= 1e12 else {
                    throw CLIError(tr("请填写正数成本或留空", "Enter a positive cost or leave it blank"))
                }
                args += ["--upgrade-cost", String(amount)]
            }
            app.insights = try await app.cli.query(Insights.self, at: app.executable, args: args)
        }
    }

    var body: some View {
        Panel(tr("按用途推荐", "Recommendations by workload"), icon: "slider.horizontal.3") {
            HStack {
                Metric(data.chip, "\(data.memoryGib) GiB")
                Metric(tr("当前可用", "Available"), gib(data.availableGib))
                Metric(tr("保留后预算", "After reserve"), gib(data.budgetGib))
            }
            HStack {
                Picker(tr("用途", "Workload"), selection: $need) {
                    ForEach(data.needs ?? ["chat"], id: \.self) { key in Text(purpose(key)).tag(key) }
                }
                Picker(tr("窗口", "Context"), selection: $context) {
                    ForEach([1024, 2048, 4096, 8192, 16384, 32768, 65536, 131072], id: \.self) { n in
                        Text("\(n / 1024)K").tag(n)
                    }
                }
                TextField(tr("升级净成本（可选）", "Net upgrade cost (optional)"), text: $cost)
                    .textFieldStyle(.roundedBorder).frame(maxWidth: 190)
                Button(tr("计算", "Calculate"), action: update).buttonStyle(.borderedProminent)
            }
            Text(purpose(data.need ?? "chat") + " · \((data.context ?? 8192) / 1024)K")
                .font(.subheadline.bold())
            ForEach(data.recommendations) { row in
                Divider()
                HStack {
                    Text([row.model, row.quantization, provenance(row.source)].joined(separator: " · ")).bold()
                    Spacer()
                    if let speed = row.generationTps { Text(rate(speed)) }
                    if row.fit == "blocked" { Text(label("blocked")).foregroundStyle(.orange) }
                }
                if let bytes = row.requiredGib {
                    Text(tr("权重与 KV", "Weights and KV") + " · " + gib(bytes))
                } else if let bytes = row.weightsGib {
                    Text(tr("仅权重", "Weights only") + " · " + gib(bytes))
                }
                Text(row.reason).font(.caption).foregroundStyle(.secondary)
            }
        }
        Panel(tr("升级收益", "Upgrade calculator"), icon: "desktopcomputer") {
            Text(tr("只比较来源、模型、量化、窗口和工作负载一致的实测。每项成本使用你输入的货币单位。",
                    "Only like-for-like measurements with matching provenance are compared. Costs use your input currency."))
                .foregroundStyle(.secondary)
            if let upgrades = data.upgrades, !upgrades.isEmpty {
                ForEach(upgrades) { row in upgrade(row) }
            } else {
                Text(tr("暂无可比芯片。需要当前配置和目标 Mac 的配对记录。",
                        "No matching chips yet. Both this configuration and the target Mac need comparable records."))
            }
        }
        .onAppear {
            need = data.need ?? "chat"
            context = data.context ?? 8192
        }
    }

    @ViewBuilder private func upgrade(_ row: Insights.Upgrade) -> some View {
        Divider()
        Text([row.model, row.quantization, labBackend(row.backend), provenance(row.source)].joined(separator: " · "))
        Text("\(row.fromChip) · \(row.fromMemoryGib) GiB (n=\(row.fromCount)) → \(row.toChip) · \(row.toMemoryGib) GiB (n=\(row.toCount))").bold()
        Text(rate(row.fromTps) + " → " + rate(row.toTps))
        HStack {
            Metric(tr("速度变化", "Speed delta"), String(format: "%+.1f%%", row.speedPct))
            Metric(tr("内存变化", "Memory delta"), String(format: "%+d GiB", row.memoryGibDelta))
            Metric("token/J", row.efficiencyPct.map { String(format: "%+.1f%%", $0) } ?? "—")
            Metric(tr("每新增 token/s 成本", "Cost per extra token/s"), row.costPerTps.map { String(format: "%.2f", $0) } ?? "—")
        }
    }
}
