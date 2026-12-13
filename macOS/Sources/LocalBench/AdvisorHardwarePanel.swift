import BenchCore
import SwiftUI

@MainActor
struct AdvisorHardwarePanel: View {
    @EnvironmentObject private var app: Workspace
    let mode: String
    @AppStorage("advisorNeed") private var need = AdvisorNeed.chat
    @State private var runtime = "llama.cpp"
    @State private var kv = "f16"
    @State private var bits = 0
    @State private var fields = [
        String(ProcessInfo.processInfo.physicalMemory >> 30), "8192", "", "1", "2", "25",
        "", "8", "128", "", "", "", "USD", "0", "", "", "0.30", "2", "8", "100000", "0.5"
    ]
    @State private var offers = ["M4 Pro,48,", "M4 Max,64,"]
    @State private var data: CapacityScenario?
    @State private var limit = 20

    private var shopping: Bool { mode == "shopping" }
    private var mapping: Bool { mode == "compatibility" }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Panel(tr("模型与工作量", "Model and workload"), icon: "memorychip") {
                selectors
                if shopping { prices }
                HStack {
                    Text(tr("预估仅用于选型，运行前请在实验室预检。", "Estimates for planning. Run Lab preflight before loading."))
                        .foregroundStyle(.secondary)
                    Spacer()
                    Button(tr("计算", "Calculate"), action: calculate).buttonStyle(.borderedProminent)
                }
            }.textFieldStyle(.roundedBorder)
            if let result = data {
                Text(result.caveat).foregroundStyle(.secondary)
                if let rows = result.offers { offerList(rows, result) }
                if let rows = result.matrix { map(rows, result) }
                if !mapping && !shopping {
                    Panel(tr("预计内存用量", "Estimated memory"), icon: "chart.bar.xaxis") { footprint(result.projection) }
                }
            }
        }.disabled(app.busy)
            .onAppear { if !shopping { calculate() } }
            .onChange(of: fields) { _ in data = nil }
            .onChange(of: offers) { _ in data = nil }
            .onChange(of: need) { _ in data = nil }
            .onChange(of: bits) { _ in data = nil }
            .onChange(of: kv) { _ in data = nil }
            .onChange(of: runtime) { _ in data = nil }
    }

    @ViewBuilder private var selectors: some View {
        HStack {
            if !mapping {
                Picker(tr("用途", "Workload"), selection: $need) {
                    ForEach(AdvisorNeed.allCases) { Text(advisorName($0.rawValue)).tag($0) }
                }
            }
            Picker(tr("框架", "Runtime"), selection: $runtime) {
                ForEach(TuningOption.runtimes, id: \.self) { Text($0).tag($0) }
            }
            Picker("KV", selection: $kv) {
                ForEach(["f16", "q8_0", "q4_0"], id: \.self) { Text($0).tag($0) }
            }
        }
        if runtime != "llama.cpp" && kv != "f16" {
            Text(tr("此入口仅展示 KV 内存假设，未验证运行支持。", "KV memory scenario only. Runtime support is unverified.")).foregroundStyle(.orange)
        }
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 140))], alignment: .leading) {
            if !shopping { field(0, tr("内存 GiB", "RAM GiB")) }
            if !mapping {
                field(1, tr("上下文", "Context"))
                field(2, tr("参数量 B，留空自动", "Size B, blank for auto"))
                Picker(tr("精度", "Bits"), selection: $bits) {
                    Text(tr("自动", "Auto")).tag(0)
                    ForEach([4, 6, 8, 16], id: \.self) { Text(String($0)).tag($0) }
                }
            }
            field(3, tr("并发槽位", "Slots"))
            field(4, tr("工作区 GiB", "Workspace GiB"))
            if !mapping { field(5, tr("权重增长 %", "Weight growth %")) }
            if shopping || mapping { field(10, tr("可选模型名", "Optional model label")) }
        }
        DisclosureGroup(tr("KV 布局与权重", "KV layout and weights")) {
            HStack {
                if !mapping { field(6, tr("层数", "Layers")) }
                field(7, "KV heads")
                field(8, "Head dimension")
                if !mapping { field(9, tr("实际权重 GiB", "Actual weights GiB")) }
            }
        }
    }

    @ViewBuilder private var prices: some View {
        Divider()
        Text(tr("自填报价，每行填写芯片、内存 GiB、价格，以英文逗号分隔。第一行是对比基准。", "Enter your own offers as chip, RAM GiB, price. The first entry is the baseline."))
        ForEach(offers.indices, id: \.self) { index in
            HStack {
                TextField("M4 Pro,48,…", text: $offers[index])
                Button { offers.remove(at: index) } label: { Image(systemName: "minus.circle") }.disabled(offers.count == 1)
            }
        }
        HStack {
            Button(tr("增加报价", "Add offer")) { offers.append("") }.disabled(offers.count >= 64)
            field(11, tr("净预算", "Net budget"))
            field(12, tr("货币", "Currency"))
            field(13, tr("旧机折抵", "Trade-in"))
        }
        DisclosureGroup(tr("回本模拟（假设各报价使用相同功耗和速度）", "Payback scenario with the same assumed power and speed for all offers")) {
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 128))], alignment: .leading) {
                field(14, "W")
                field(15, "token/s")
                field(16, tr("电价 / kWh", "Price / kWh"))
                field(17, tr("API 输入 / 百万", "API input / 1M"))
                field(18, tr("API 输出 / 百万", "API output / 1M"))
                field(19, tr("每日 token", "Tokens/day"))
                field(20, tr("输入占比", "Input share"))
            }
        }
    }

    private func field(_ index: Int, _ caption: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(caption).font(.caption).foregroundStyle(.secondary)
            TextField(caption, text: $fields[index])
        }
    }

    private func calculate() {
        var args = [mode, "--language", app.language, "--runtime", runtime, "--kv", kv, "--need", need.rawValue]
        let keys = ["memory", "context", "size", "slots", "workspace", "growth", "layers", "kv-heads", "head-dim",
                    "weights-gib", "model", "budget", "currency", "trade-in", "watts", "tps", "electricity", "api-input",
                    "api-output", "tokens-per-day", "input-share"]
        for index in fields.indices {
            if shopping && index == 0 || !shopping && index >= 11 { continue }
            if mapping && [1,2,5,6,9].contains(index) { continue }
            let value = fields[index].trimmingCharacters(in: .whitespacesAndNewlines)
            if !value.isEmpty { args += ["--" + keys[index], value] }
        }
        if bits > 0 && !mapping { args += ["--bits", String(bits)] }
        if shopping {
            guard !fields[11].isEmpty else {
                app.notice = tr("请填写预算与报价。", "Enter a budget and prices.")
                return
            }
            for offer in offers { args += ["--offer", offer] }
        }
        let request = args
        app.perform {
            data = try await app.cli.query(CapacityScenario.self, at: app.executable, args: request)
            limit = 20
        }
    }

    private func shade(_ key: String) -> Color {
        switch key {
        case "red": return .red
        case "amber": return .orange
        default: return .green
        }
    }

    private func map(_ rows: [CapacityScenario.Band], _ result: CapacityScenario) -> some View {
        Panel(tr("预计余量 GiB", "Projected headroom GiB"), icon: "square.grid.3x3") {
            Text(tr("绿 ≥ 10% · 黄 < 10% · 红为超预算。这里只计算容量。", "Green ≥ 10% · Amber < 10% · Red over budget. Capacity only."))
            Grid(alignment: .leading, horizontalSpacing: 20) {
                GridRow {
                    Text(tr("框架", "Runtime"))
                    Text(tr("入口", "Path"))
                    Text(tr("槽位支持", "Requested slots"))
                    Text(tr("手动 KV", "KV control"))
                }.foregroundStyle(.secondary)
                ForEach(result.support ?? []) { item in
                    GridRow {
                        Text(item.runtime)
                        Text(item.managed ? tr("受管", "Managed") : "API")
                        Image(systemName: item.slotsSupported ? "checkmark.circle" : "xmark.circle")
                            .foregroundStyle(item.slotsSupported ? Color.teal : Color.red)
                        Text(item.explicitKv ? "F16 · Q8 · Q4" : tr("框架默认", "Runtime default"))
                    }
                }
            }
            ScrollView(.horizontal) {
                Grid(alignment: .leading, horizontalSpacing: 4, verticalSpacing: 4) {
                    GridRow {
                        Text(runtime)
                        ForEach(result.contexts ?? [], id: \.self) { Text(String($0)) }
                    }.fontWeight(.semibold)
                    ForEach(rows) { row in
                        GridRow {
                            Text(row.id).frame(width: 88, alignment: .leading)
                            ForEach(row.cells, id: \.context) { cell in
                                Text(String(format: "%+.1f", cell.marginGib))
                                    .frame(width: 62, height: 24)
                                    .background(shade(cell.color).opacity(0.22), in: RoundedRectangle(cornerRadius: 4))
                                    .help("KV " + advisorAmount(cell.cacheGib) + " GiB")
                            }
                        }
                    }
                }.monospacedDigit()
            }
            Divider()
            Text(tr("本机同内存实测，按框架单列", "Local observations at this RAM size by runtime")).bold()
            if let samples = result.observed, !samples.isEmpty {
                ForEach(Array(samples.prefix(limit))) { row in
                    Text([row.model, row.quantization, row.runtime, row.kv, String(row.context) + " ctx", rate(row.throughputTps), String(row.run.prefix(8))].joined(separator: " · "))
                }
                if samples.count > limit { Button(tr("显示更多", "Show more")) { limit += 20 } }
            } else {
                Text(tr("暂无已核实的同机记录。", "No identified local measurements.")).foregroundStyle(.secondary)
            }
        }
    }

    @ViewBuilder private func footprint(_ p: CapacityScenario.Projection) -> some View {
        Text("\(advisorAmount(p.size))B · \(p.bits) bit · \(p.context) ctx · KV \(p.kv) ×\(p.slots) · \(p.layers) layers")
            .font(.callout)
        ProgressView(value: min(p.requiredGib + p.reserveGib, Double(p.memory)), total: Double(p.memory))
            .tint(shade(p.color))
        HStack {
            Metric(tr("权重 GiB", "Weights GiB"), advisorAmount(p.weightsGib))
            Metric("KV GiB", advisorAmount(p.cacheGib))
            Metric(tr("系统预留 GiB", "Reserve GiB"), advisorAmount(p.reserveGib))
            Metric(tr("容量上限 ctx", "Capacity cap ctx"), String(p.contextCeiling))
        }
        HStack {
            Metric(tr("剩余 GiB", "Margin GiB"), advisorAmount(p.marginGib))
            Metric(tr("增长后余量 GiB", "After growth GiB"), advisorAmount(p.futureMarginGib), "+" + advisorAmount(p.growthPct) + "%")
            Metric(tr("工作区 GiB", "Workspace GiB"), advisorAmount(p.workspaceGib))
        }
    }

    private func offerView(_ item: CapacityScenario.Offer, currency: String) -> some View {
        let name: String = "\(item.chip) · \(item.memory) GiB"
        let prices: String = "\(currency) \(advisorAmount(item.price)) → \(advisorAmount(item.net))"
        let base: String = tr("相对首项", "Compared with first")
        let delta: String = "\(base) · Δ \(advisorAmount(item.netDelta)) · Δ \(advisorAmount(item.marginDeltaGib)) GiB"
        return VStack(alignment: .leading, spacing: 10) {
            Divider()
            HStack {
                if item.recommended { Image(systemName: "star.fill").foregroundStyle(.teal) }
                Text(name).bold()
                Spacer()
                if !item.withinBudget { Text(tr("超预算", "Over budget")).foregroundStyle(.red) }
                if !item.candidate { Text(tr("不推荐", "Excluded")).foregroundStyle(.orange) }
                Text(prices)
            }
            footprint(item.projection)
            Text(delta).font(.caption).foregroundStyle(.secondary)
            if let days = item.scenarioBreakEvenDays {
                Text(tr("假设回本天数", "Scenario payback days") + " · " + advisorAmount(days))
            }
        }
    }

    private func offerList(_ rows: [CapacityScenario.Offer], _ result: CapacityScenario) -> some View {
        Panel(tr("自填价格与预计余量", "Your prices and projected headroom"), icon: "desktopcomputer") {
            ForEach(rows) { item in
                offerView(item, currency: result.currency ?? "")
            }
            Divider()
            Text(tr("同配置实测性价比（默认缓存）", "Matched value measurements with default cache")).bold()
            if result.comparisons?.isEmpty != false {
                Text(tr("请输入精确模型名称。无同源同负载对照时不推测速度。", "Enter an exact model label. Speed requires a matched workload and source.")).foregroundStyle(.secondary)
            }
            ForEach(result.comparisons ?? []) { item in
                VStack(alignment: .leading) {
                    Text([item.bestValue ? "★" : "", item.chip, String(item.memory) + " GiB", rate(item.tps),
                          advisorAmount(item.speedPct) + "%", advisorAmount(item.costPerTps) + " / (token/s)"].joined(separator: " · "))
                    Text([item.model, item.source, item.cohort, "n=" + String(item.count)].joined(separator: " · ")).font(.caption)
                }
            }
            ForEach(result.warnings ?? [], id: \.self) { Text($0).foregroundStyle(.orange) }
        }
    }
}
