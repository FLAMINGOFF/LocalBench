import BenchCore
import SwiftUI

@MainActor
struct LabResults: View {
    @EnvironmentObject var app: Workspace
    let report: LabReport
    @State private var suite = ""
    @State private var hiddenModels: Set<String> = []
    @State private var metric = "generation_tps"

    private var suites: [String] {
        let known = LabSuite.allCases.map(\.rawValue).filter { report.suites.contains($0) }
        return known + report.suites.filter { !known.contains($0) }
    }

    private var rows: [LabRow] {
        report.rows.filter { $0.suite == suite && !hiddenModels.contains($0.model) }
    }

    private var metrics: [String] {
        let values = Set(rows.flatMap { $0.metrics.keys })
        let preferred = ["generation_tps", "ttft_s", "throughput_tps", "total_s", "accuracy", "prompt_tokens", "completion_tokens"]
        return preferred.filter { values.contains($0) } + values.subtracting(preferred).sorted()
    }

    private var maximum: Double {
        let stats = rows.compactMap { $0.metrics[metric] }
        return max(stats.compactMap { $0.high ?? $0.mean }.max() ?? 0, 0.000001)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                heading
                if !report.rows.isEmpty {
                    comparison
                    if rows.isEmpty {
                        Text(tr("当前筛选没有匹配的记录。", "No rows match these filters."))
                    }
                    if !hiddenModels.isEmpty {
                        Text(tr("筛选仅适用于模型对比和测量明细。下方图表和导出使用完整报告。",
                                "This filter applies to the comparison and details. The charts and exports below use the full report."))
                            .font(.callout).foregroundStyle(.orange)
                    }
                    LabCharts(report: report)
                    LabExports(report: report)
                    details
                } else if report.rows.isEmpty {
                    Text(tr("未产生测量记录。", "No measurements recorded.")).foregroundStyle(.secondary)
                }
            }.padding(22).disabled(app.busy)
        }
        .onAppear { suite = suites.first ?? "" }
        .onChange(of: hiddenModels) { _ in
            if !metrics.contains(metric) { metric = metrics.first ?? "" }
        }
        .onChange(of: suite) { value in
            if value == "stress" && metrics.contains("throughput_tps") {
                metric = "throughput_tps"
            } else if value != "stress" && metrics.contains("accuracy") {
                metric = "accuracy"
            } else if value == "performance" || !metrics.contains(metric) || metric == "throughput_tps" {
                metric = metrics.first ?? ""
            }
        }
    }

    private func experimentNotes(_ config: LabSettings) -> String {
        var details: [String] = []
        if let widths = config.concurrencies { details.append(tr("并发 ", "Concurrency ") + widths) }
        if let sizes = config.batches { details.append(tr("批量 ", "Batch ") + sizes) }
        if config.think == true { details.append(tr("思考", "Thinking")) }
        if let temperature = config.temperature, temperature > 0 {
            details.append(tr("温度 ", "Temperature ") + labValue(temperature))
        }
        if let kv = config.kvTypes { details.append("KV " + kv) }
        if config.speculative == true { details.append(tr("推测解码对比", "Speculative decoding")) }
        if let format = config.format { details.append(format.uppercased()) }
        if let duration = config.duration, report.suites.contains("soak") {
            details.append(tr("持续测试 ", "Endurance ") + String(duration) + " s")
        }
        return details.joined(separator: " · ")
    }

    private var heading: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(labBackend(report.backend)).font(.title2.bold())
                Text(label(report.status)).foregroundStyle(.secondary)
                Spacer()
                Text(labDate(report.created)).foregroundStyle(.secondary)
            }
            if let config = report.settings {
                HStack {
                    if let values = config.contexts {
                        Text(tr("上下文 ", "Contexts ") + values).lineLimit(1).help(values)
                    } else if let context = config.context { Text(tr("上下文 \(context)", "Context \(context)")) }
                    if let runs = config.repeat { Text(tr("重复 \(runs) 次", "\(runs) repeats")) }
                    if let seed = config.seed { Text(tr("种子 ", "Seed ") + String(seed)) }
                    if report.quantSweep == true { Text(tr("量化对比", "Quantization sweep")) }
                    Spacer()
                    if let version = report.version { Text("v" + version) }
                }.font(.callout).foregroundStyle(.secondary)
                let variants = experimentNotes(config)
                if !variants.isEmpty {
                    Text(variants).font(.callout).foregroundStyle(.secondary)
                }
            }
            if app.labCombined {
                Label(tr("跨运行对比 · 请核对每条记录的模型和测试条件。", "Cross-run comparison · Check each model and its test settings."),
                      systemImage: "rectangle.on.rectangle").foregroundStyle(.teal)
            }
            if !app.labCombined && !app.labImported && report.status != "complete"
                && app.labHistory.first(where: { $0.id == report.run })?.resumable == true {
                Button(tr("继续未完成的评测", "Resume unfinished run")) { app.resumeLab(report.run) }
                LabRetryPanel(report: report)
            }
            if let reason = report.reason, !reason.isEmpty {
                Text(reason).foregroundStyle(.orange).textSelection(.enabled)
            }
            if report.synthetic {
                Label(tr("合成回放 · 数据仅用于验证工作流。", "Synthetic replay · Data is for testing the workflow only."), systemImage: "info.circle.fill")
                    .foregroundStyle(.orange)
            }
            if app.labImported {
                Label(tr("外部报告 · 只读展示，未核实来源。", "External report · Read-only, source unverified."), systemImage: "doc").foregroundStyle(.secondary)
            }
            HStack {
                Button(tr("打开 JSON", "Open JSON")) { app.loadLabReport() }
                if !app.labImported && !app.labCombined {
                    Button(tr("回答复核", "Answer review")) { app.toolbox = .review; app.page = .toolbox }
                    Button(tr("打开离线 HTML", "Open offline HTML")) { app.exportLabReport(open: true) }
                    Button(tr("导出 HTML、JSON 和 CSV", "Export HTML, JSON & CSV")) { app.exportLabReport() }
                    if !report.communityRows.isEmpty {
                        Spacer()
                        Button { app.labTab = .community } label: {
                            Label(tr("分享至社区…", "Share with community…"), systemImage: "square.and.arrow.up")
                        }
                    }
                }
            }
        }
    }

    private var comparison: some View {
        Panel(tr("模型对比", "Model comparison"), icon: "chart.bar.fill") {
            HStack(spacing: 24) {
                Picker(tr("评测", "Suite"), selection: $suite) {
                    ForEach(suites, id: \.self) { key in Text(labTitle(key)).tag(key) }
                }
                if !metrics.isEmpty {
                    Picker(tr("指标", "Metric"), selection: $metric) {
                        ForEach(metrics, id: \.self) { key in Text(labMetricTitle(key)).tag(key) }
                    }
                }
            }
            if report.chartModels.count > 1 {
                modelFilter
            }
            ForEach(rows.indices, id: \.self) { index in
                let row = rows[index]
                let stat = row.metrics[metric]
                VStack(alignment: .leading, spacing: 7) {
                    HStack {
                        Text(row.model).font(.headline).lineLimit(1).truncationMode(.middle)
                            .help(row.model)
                        Spacer()
                        if row.judged > 0 {
                            Text(tr("答对 \(row.passed) / \(row.judged)", "Correct \(row.passed) / \(row.judged)")).monospacedDigit()
                        }
                        Text(label(row.status)).font(.callout).foregroundStyle(.secondary)
                    }
                    if let stat, let mean = stat.mean {
                        HStack {
                            IntervalBar(mean: mean, low: stat.low, high: stat.high, maximum: maximum)
                            Text(number(mean)).monospacedDigit().bold()
                                .frame(minWidth: 70, alignment: .trailing)
                        }
                        Text(interval(stat)).font(.caption).foregroundStyle(.secondary)
                    } else {
                        Text(tr("缺少有效样本", "No valid samples")).font(.caption).foregroundStyle(.secondary)
                    }
                    evidence(row)
                }.padding(.vertical, 3)
            }
            Divider()
            Text(tr("色条表示均值，线段表示 95% 自助法置信区间，n 为有效重复次数。耗时越短越好，速度越高越好。请结合错误数和样本量判断差异。", "Bars show means and lines show bootstrap 95% confidence intervals. n counts valid repeats. Lower times and higher speeds are better. Check errors and sample counts before comparing."))
                .font(.caption).foregroundStyle(.secondary)
        }
    }

    private var modelFilter: some View {
        HStack {
            Menu(tr("筛选模型或运行", "Filter models or runs")) {
                Button(tr("显示全部", "Show all")) { hiddenModels = [] }
                Divider()
                ForEach(report.chartModels, id: \.self) { model in
                    Toggle(model, isOn: Binding(get: { !hiddenModels.contains(model) }, set: { visible in
                        if visible { hiddenModels.remove(model) } else { hiddenModels.insert(model) }
                        if !metrics.contains(metric) { metric = metrics.first ?? "" }
                    }))
                }
            }.fixedSize()
            Text(tr("当前图表 \(rows.count) 条", "\(rows.count) plotted rows"))
                .font(.caption).foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private func evidence(_ row: LabRow) -> some View {
        if metric == "generation_tps" && row.metrics[metric]?.mean != nil {
            let sources = row.generationSources
            let titles = ["server": tr("服务端计时", "Server timer"), "native": tr("引擎原生计时", "Native timer"),
                          "synthetic": tr("合成速度", "Synthetic speed"), "estimated": tr("按可见输出流估计", "Estimated from visible output")]
            let names = sources.sorted().map { titles[$0] ?? tr("来源未核实", "Unverified source") }
            Text(names.isEmpty ? tr("来源未核实", "Unverified source") : names.joined(separator: "、"))
                .font(.caption).foregroundStyle(sources.contains("estimated") ? Color.orange : Color.secondary)
        }
        if row.suite == "stress", let latency = row.latencyS {
            Text(tr("单次耗时　P50 ", "Request latency P50 ") + seconds(latency.p50) + "　P95 " + seconds(latency.p95))
                .font(.callout).monospacedDigit()
        }
        if let compare = row.comparison {
            if !compare.identicalWorkload {
                Text(tr("两组任务不同，不能直接归因。", "These workloads differ. The comparison is inconclusive.")).foregroundStyle(.orange)
            } else if let delta = compare.metrics[metric]?.percent {
                Text(tr("较首个完整结果 ", "vs. first complete result ") + compare.baseline + "　" + String(format: "%+.1f%%", delta))
                    .foregroundStyle(.secondary).font(.caption)
            }
        }
        if let count = row.unverified, count > 0 {
            Text(tr("有 \(count) 个样本未验证。", "\(count) unverified samples.")).foregroundStyle(.orange)
        }
        if let reason = row.reason, !reason.isEmpty {
            Text(reason).foregroundStyle(.orange).textSelection(.enabled)
        }
    }

    private var details: some View {
        Panel(tr("测量明细", "Measurement details"), icon: "tablecells") {
            Text(report.run).font(.caption.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
            if let pair = report.powerPair {
                Text(tr("供电对照匹配行数", "Matched power comparisons") + "  " + String(pair.matched))
            }
            ForEach(rows.indices, id: \.self) { index in
                let row = rows[index]
                DisclosureGroup {
                    LabEvidenceDetails(row: row)
                    if let digest = row.swePredictions?.sha256 {
                        Text("SWE SHA-256  " + digest).font(.caption.monospaced()).textSelection(.enabled)
                    }
                    exceptions(row)
                    Grid(alignment: .leading, horizontalSpacing: 22, verticalSpacing: 9) {
                        ForEach(metrics, id: \.self) { key in
                            if let stat = row.metrics[key] {
                                GridRow {
                                    Text(labMetricTitle(key))
                                    Text(number(stat.mean)).monospacedDigit()
                                    Text(interval(stat)).foregroundStyle(.secondary)
                                }
                            }
                        }
                    }.frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 9)
                } label: {
                    HStack {
                        Text(row.model).lineLimit(1).truncationMode(.middle)
                        Spacer()
                        Text(tr("样本 \(row.count) · 错误 \(row.errors)", "Samples \(row.count) · Errors \(row.errors)"))
                    }
                }
            }
        }
    }

    @ViewBuilder private func exceptions(_ row: LabRow) -> some View {
        let issues = (row.samples ?? []).filter {
            ["error", "unverified", "fail"].contains($0.status ?? "")
        }
        if !issues.isEmpty {
            DisclosureGroup(tr("异常与未通过样本 · ", "Errors & failed samples · ") + String(issues.count)) {
                LazyVStack(alignment: .leading, spacing: 6) {
                    ForEach(issues.indices, id: \.self) { i in
                        let sample = issues[i]
                        let round = sample.repeat.map { tr("第 ", "Round ") + String($0) + tr(" 轮", " ") }
                        let parts = [sample.id, round, label(sample.status ?? ""), sample.reason]
                        Text(parts.compactMap { $0 }.joined(separator: " · ")).textSelection(.enabled)
                    }
                }
            }
        }
    }

    private func interval(_ stat: LabStat) -> String {
        guard let low = stat.low, let high = stat.high else { return tr("n = \(stat.n) · 区间未测", "n = \(stat.n) · Interval unavailable") }
        return tr("n = \(stat.n) · 95% 区间　\(number(low)) ～ \(number(high))", "n = \(stat.n) · 95% CI \(number(low)) – \(number(high))")
    }

    private func number(_ value: Double?) -> String {
        guard let value else { return "—" }
        return value.formatted(.number.precision(.fractionLength(0...3)))
    }
}

private struct IntervalBar: View {
    let mean: Double
    let low, high: Double?
    let maximum: Double

    private func width(_ value: Double, _ size: CGFloat) -> CGFloat {
        size * CGFloat(max(0, min(1, value / maximum)))
    }

    var body: some View {
        GeometryReader { proxy in
            let size = proxy.size.width
            ZStack(alignment: .leading) {
                Capsule().fill(.secondary.opacity(0.12))
                Capsule().fill(.teal.opacity(0.65)).frame(width: width(mean, size))
                if let low, let high, high >= low {
                    let left = width(low, size)
                    let right = width(high, size)
                    Path { line in
                        line.move(to: CGPoint(x: left, y: 6))
                        line.addLine(to: CGPoint(x: right, y: 6))
                        for x in [left, right] {
                            line.move(to: CGPoint(x: x, y: 1))
                            line.addLine(to: CGPoint(x: x, y: 11))
                        }
                    }.stroke(.primary, lineWidth: 1.5)
                }
            }
        }.frame(height: 12).accessibilityHidden(true)
    }
}

func labMetricTitle(_ key: String) -> String {
    switch key {
    case "stream_jitter_s": return tr("分片间隔标准差 · 秒", "Chunk gap SD · s")
    case "stream_gap_count": return tr("流式间隔数", "Chunk gaps")
    case "stream_gap_mean_s": return tr("平均分片间隔 · 秒", "Mean chunk gap · s")
    case "stream_gap_max_s": return tr("最长分片间隔 · 秒", "Longest chunk gap · s")
    case "stream_gap_p95_s": return tr("分片间隔 P95 · 秒", "Chunk gap P95 · s")
    case "stream_gap_p99_s": return tr("分片间隔 P99 · 秒", "Chunk gap P99 · s")
    case "stream_gap_p999_s": return tr("分片间隔 P99.9 · 秒", "Chunk gap P99.9 · s")
    case "first_turn_ttft_s": return tr("首轮首字 · 秒", "Initial TTFT · s")
    case "continued_turn_ttft_s": return tr("续聊首字 · 秒", "Follow-up TTFT · s")
    case "first_turn_total_s": return tr("首轮总时长 · 秒", "Initial latency · s")
    case "continued_turn_total_s": return tr("续聊总时长 · 秒", "Follow-up latency · s")
    case "first_turn_generation_tps": return tr("首轮生成 · token/s", "Initial generation · token/s")
    case "continued_turn_generation_tps": return tr("续聊生成 · token/s", "Follow-up generation · token/s")
    case "reclaimed_bytes": return tr("卸载后内存回收 · 字节", "Memory recovered · bytes")
    case "post_unload_delta_bytes": return tr("卸载后内存净变化 · 字节", "Net memory change · bytes")
    case "moe_active_experts": return tr("实测每 token 专家数", "Observed experts per token")
    case "moe_peak_share": return tr("最繁忙专家占比", "Busiest expert share")
    case "moe_used_fraction": return tr("专家覆盖率", "Expert coverage")
    case "external_power_w": return tr("外部仪表 · W", "External meter · W")
    case "agreement": return tr("全体裁判一致率", "Unanimous ratings")
    case "pairwise_agreement": return tr("裁判两两一致率", "Pairwise agreement")
    case "fleiss_kappa": return tr("Fleiss κ", "Fleiss κ")
    case "ttft_s": return tr("首段等待（秒）", "TTFT (s)")
    case "generation_tps": return tr("生成速度（token/s）", "Generation (tokens/s)")
    case "throughput_tps": return tr("总吞吐（token/s）", "Total throughput (tokens/s)")
    case "total_s": return tr("整题耗时（秒）", "Total time (s)")
    case "prompt_tokens": return tr("输入 token", "Prompt tokens")
    case "completion_tokens": return tr("生成 token", "Completion tokens")
    case "prompt_tps": return tr("后端输入速度（token/s）", "Backend prefill (tokens/s)")
    case "input_tps": return tr("输入速度（token/s）", "Prefill (tokens/s)")
    case "accuracy": return tr("正确率（0–1）", "Accuracy (0–1)")
    case "error_rate": return tr("错误率（0–1）", "Error rate (0–1)")
    case "peak_memory": return tr("峰值内存（字节）", "Peak memory (bytes)")
    case "reasoning_tokens": return tr("思考 token", "Reasoning tokens")
    case "cache_hits": return tr("缓存命中 token", "Cached tokens")
    case "requests_s": return tr("每秒请求数", "Requests/s")
    case "wall_s": return tr("并发批次耗时（秒）", "Batch latency (s)")
    case "prefill_power_w": return tr("预填充功耗（W）", "Prefill power (W)")
    case "decode_power_w": return tr("解码功耗（W）", "Decode power (W)")
    case "kv_occupancy_pct": return tr("KV 占用率（%）", "KV occupancy (%)")
    case "kv_growth_tokens": return tr("KV 增长 token", "KV growth (tokens)")
    case "reasoning_fraction": return tr("思考占比", "Reasoning fraction")
    case "visible_tps": return tr("可见输出速度（token/s）", "Visible output (tokens/s)")
    case "active_expert_fraction": return tr("激活专家占比", "Active expert fraction")
    case "swap_growth_bytes": return tr("交换增长（字节）", "Swap growth (bytes)")
    case "memory_slope_bytes_s": return tr("内存增长速度（字节/秒）", "Memory slope (bytes/s)")
    case "judge_score": return tr("评委分数", "Judge score")
    case "cold_s": return tr("冷启动（秒）", "Cold start (s)")
    case "warm_s": return tr("热启动（秒）", "Warm start (s)")
    case "load_s": return tr("模型加载（秒）", "Model load (s)")
    case "joules_per_token": return tr("每 token 能耗（J）", "Energy (J/token)")
    case "power_w": return tr("功耗（W）", "Power (W)")
    case "cpu_pct": return tr("CPU 使用率（%）", "CPU usage (%)")
    case "gpu_pct": return tr("GPU 使用率（%）", "GPU usage (%)")
    case "temperature_c": return tr("温度（°C）", "Temperature (°C)")
    case "bandwidth_gbps": return tr("内存带宽（GB/s）", "Memory bandwidth (GB/s)")
    case "bandwidth_pct": return tr("内存带宽占用（%）", "Bandwidth utilization (%)")
    case "peak_memory_bytes": return tr("整机峰值（字节）", "Peak system memory (bytes)")
    case "decline_pct": return tr("速度下降（%）", "Speed decline (%)")
    case "hallucination_rate": return tr("幻觉率（0–1）", "Hallucination rate (0–1)")
    case "draft_tokens": return tr("草稿 token", "Draft tokens")
    case "accepted_tokens": return tr("接受的 token", "Accepted tokens")
    case "draft_acceptance": return tr("草稿接受率", "Draft acceptance")
    case "recall_at_1": return tr("首位召回率", "Recall@1")
    case "pass_at_k": return "Pass@k"
    case "prefix_first_s": return tr("首次前缀（秒）", "First prefix (s)")
    case "prefix_replay_s": return tr("重复前缀（秒）", "Repeated prefix (s)")
    case "prefix_hit_fraction": return tr("前缀命中占比", "Prefix hit fraction")
    case "weight_rate_gbps": return tr("估算权重带宽（GB/s）", "Estimated weight rate (GB/s)")
    case "weight_peak_pct": return tr("估算峰值带宽利用率（%）", "Estimated bandwidth share (%)")
    case "compute_peak_pct": return tr("估算峰值算力利用率（%）", "Estimated compute share (%)")
    case "estimated_tflops": return tr("估算算力（TFLOPS）", "Estimated compute (TFLOPS)")
    case "load_disk_read_bytes": return tr("加载读取（字节）", "Load reads (bytes)")
    case "load_disk_write_bytes": return tr("加载写入（字节）", "Load writes (bytes)")
    case "load_disk_read_mbps": return tr("加载读取速度（MB/s）", "Load reads (MB/s)")
    case "kv_tokens": return "KV tokens"
    case "kv_loss_pp": return tr("KV 精度损失（百分点）", "KV accuracy loss (pp)")
    case "weights_loss_pp": return tr("权重精度损失（百分点）", "Weight accuracy loss (pp)")
    case "mrr": return tr("平均倒数排名", "Mean reciprocal rank")
    case "items_s": return tr("每秒处理项数", "Items/s")
    default: return key
    }
}

private struct LabEvidenceDetails: View {
    let row: LabRow

    private func timing(_ name: String, n: Int, p50: Double?, p90: Double?, p95: Double?, p99: Double?, p999: Double?) -> some View {
        let labels = [name, "n = " + String(n), "P50 " + seconds(p50), "P90 " + seconds(p90), "P95 " + seconds(p95),
                      "P99 " + seconds(n >= 100 ? p99 : nil), "P99.9 " + seconds(n >= 1000 ? p999 : nil)]
        return Text(labels.joined(separator: "   ·   ")).monospacedDigit().foregroundStyle(.secondary)
    }

    var body: some View {
        if let stat = row.latencyS {
            timing(tr("耗时", "Latency"), n: stat.n, p50: stat.p50, p90: stat.p90, p95: stat.p95, p99: stat.p99, p999: stat.p999)
        }
        if let stat = row.ttftS {
            timing("TTFT", n: stat.n ?? 0, p50: stat.p50, p90: stat.p90, p95: stat.p95, p99: stat.p99, p999: stat.p999)
        }
        if row.latencyS != nil || row.ttftS != nil {
            Text(tr("P99 和 P99.9 至少需要 100 和 1,000 次观测。", "P99 and P99.9 require 100 and 1,000 observations."))
                .font(.caption).foregroundStyle(.secondary)
        }
        if row.paused == true {
            Text(tr("测量中曾暂停。", "Paused during measurement.")).foregroundStyle(.orange)
        }
        if let source = row.telemetry?.powerSource {
            Text(tr("电源", "Power source") + " · " + source.uppercased())
        }
        if let changes = row.powerComparison {
            Text(tr("电池相对接电", "Battery vs AC")).bold()
            ForEach(changes.keys.sorted(), id: \.self) { key in
                Text(labMetricTitle(key) + "  " + String(format: "%+.1f%%", changes[key] ?? 0))
            }
        }
        if let event = row.telemetry?.pressureOnset {
            Text(tr("首次内存压力或交换增长", "First pressure or swap event") + "  " + seconds(event.elapsedS))
                .foregroundStyle(.orange)
        }
        if let test = row.endurance {
            Text(String(test.hours) + " h  ·  " + (test.verified ? tr("已核实", "Verified") : tr("未核实", "Unverified")))
            if !test.verified { Text(test.reasons.joined(separator: " · ")).foregroundStyle(.orange) }
        }
    }
}
