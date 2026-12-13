import BenchCore
import SwiftUI

private func adviceText(_ zh: String, _ en: String, _ ja: String, _ ko: String) -> String {
    switch UserDefaults.standard.string(forKey: "appLanguage") {
    case "ja": return ja
    case "ko": return ko
    default: return tr(zh, en)
    }
}

func advisorName(_ key: String) -> String {
    switch key {
    case "batch": return adviceText("批量", "Batch", "バッチ", "배치")
    case "concurrency": return adviceText("并发", "Concurrency", "並列数", "동시 요청")
    case "context": return adviceText("上下文", "Context", "コンテキスト", "컨텍스트")
    case "framework": return adviceText("推理框架", "Runtime", "実行環境", "런타임")
    case "model": return tr("模型", "Model")
    case "os": return "OS"
    case "localbench": return "LocalBench"
    case "kv": return "KV"
    case "quantization": return adviceText("权重量化", "Quantization", "量子化", "양자화")
    case "chat": return tr("日常对话", "Chat")
    case "writing": return tr("写作", "Writing")
    case "coding": return tr("编程", "Coding")
    case "reasoning": return tr("推理", "Reasoning")
    case "long": return tr("长文", "Long documents")
    case "vision": return tr("视觉", "Vision")
    case "rag": return "RAG"
    case "agent": return tr("工具调用", "Agent & tools")
    default: return key
    }
}

func advisorAmount(_ value: Double?) -> String {
    value.map { String(format: "%.4g", $0) } ?? "—"
}

@MainActor
struct AdvisorPanel: View {
    @EnvironmentObject private var app: Workspace
    @AppStorage("advisorNeed") private var need = AdvisorNeed.chat
    @State private var report: AdvisorReport?
    @State private var runs = ""
    @State private var p95 = ""
    @State private var quantized = false
    @State private var cache = false
    @State private var inputs = ["100000", "0.5", "0.30", "2", "8", "0", "", ""]
    @State private var manual = false
    @State private var expanded = false
    @State private var view = 0
    @State private var section = 0
    @AppStorage("advisorGoal") private var goal = "balanced"
    @State private var limit = 20

    private var title: String {
        adviceText("自动调优", "Automatic tuning", "自動調整", "자동 최적화")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Picker("", selection: $section) {
                Text(title).tag(0)
                Text(tr("性能医生", "Performance Doctor")).tag(1)
                Text(tr("兼容性矩阵", "Compatibility map")).tag(2)
                Text(tr("选购与升级", "Mac shopping")).tag(3)
                Text(tr("容量模拟", "Capacity")).tag(4)
            }.pickerStyle(.segmented).disabled(app.busy)
            switch section {
            case 1: PerformanceDoctorPanel()
            case 2: AdvisorHardwarePanel(mode: "compatibility")
            case 3: AdvisorHardwarePanel(mode: "shopping")
            case 4: AdvisorHardwarePanel(mode: "simulate")
            default: tuning
            }
        }
    }

    private var tuning: some View {
        VStack(alignment: .leading, spacing: 16) {
            controls
            if let options = report?.recommendations {
                TuningActions(options: options, synthetic: report?.synthetic == true)
            }
            costPanel
            if let result = report {
                if result.synthetic {
                    Label(adviceText("合成数据仅用于演示", "Synthetic demonstration only",
                                     "デモ用の合成データ", "시연용 모의 데이터"), systemImage: "info.circle")
                        .foregroundStyle(.orange)
                }
                Text(result.caveat).foregroundStyle(.secondary)
                results(result)
            }
        }
        .onAppear { if report == nil { refresh() } }
    }

    private var controls: some View {
        Panel(title, icon: "slider.horizontal.3") {
            Picker(tr("目标", "Goal"), selection: $goal) {
                ForEach(TuningOption.goals, id: \.self) { Text(TuningOption.title($0)).tag($0) }
            }.pickerStyle(.segmented)
                .onChange(of: goal) { _ in refresh() }
            HStack {
                Picker(tr("用途", "Workload"), selection: $need) {
                    ForEach(AdvisorNeed.allCases) { item in Text(advisorName(item.rawValue)).tag(item) }
                }
                TextField("P95 ≤ s", text: $p95).frame(width: 110)
                    .help(adviceText("留空表示不限响应时间", "Blank for no latency limit",
                                     "空白の場合は遅延制限なし", "빈칸은 지연 제한 없음"))
                Button(tr("刷新", "Refresh"), action: refresh).buttonStyle(.borderedProminent)
            }
            HStack {
                TextField(adviceText("运行编号，逗号分隔。留空读取最近 64 次实测", "Run IDs separated by commas, or the last 64 real runs",
                                     "実行 ID をカンマ区切りで入力。空欄なら直近の実測 64 件", "실행 ID를 쉼표로 구분. 비우면 최근 실측 64개"), text: $runs)
                if let current = app.labReport, !app.labImported, !app.labCombined {
                    Button(adviceText("当前报告", "Current report", "現在のレポート", "현재 보고서")) {
                        runs = current.run
                        refresh()
                    }
                }
            }
            Divider()
            Text([app.labDraft.backend.title, app.labDraft.models.joined(separator: ", ")].joined(separator: " · "))
                .lineLimit(2).textSelection(.enabled)
            HStack {
                Toggle(advisorName("quantization"), isOn: $quantized)
                if app.labDraft.backend == .gguf { Toggle("KV · F16 / Q8 / Q4", isOn: $cache) }
                Spacer()
                Button(adviceText("编辑模型", "Edit models", "モデルを編集", "모델 편집")) { openSetup() }
                Button(adviceText("准备参数扫描", "Prepare sweep", "測定を準備", "스윕 준비"), action: prepare)
            }
            Text(adviceText("保留所选模型和入口，重设其余草稿。预览后手动开始，完成后在此选择当前报告。",
                            "Keep selected models and backend, reset other draft options. Preview and start in Lab, then select Current report here.",
                            "モデルと接続先を保持し、他の設定をリセットします。ラボで確認して開始し、完了後に現在のレポートを選択します。",
                            "선택한 모델과 백엔드를 유지하고 나머지 설정을 초기화합니다. 실험실에서 확인 및 시작 후 현재 보고서를 선택하세요."))
                .font(.caption).foregroundStyle(.secondary)
        }.textFieldStyle(.roundedBorder).disabled(app.busy)
    }

    private func openSetup() {
        app.labTab = .setup
        app.page = .lab
    }

    private func prepare() {
        guard let draft = need.sweep(using: app.labDraft, quantized: quantized,
                                     cache: cache && app.labDraft.backend == .gguf) else {
            app.notice = adviceText("请选择支持该用途的模型和入口。", "Select a compatible model and backend.",
                                    "対応するモデルと接続先を選択してください。", "호환 모델과 백엔드를 선택하세요.")
            return
        }
        app.labDraft = draft
        app.retainCases = false
        openSetup()
        app.previewLabPlan()
    }

    private func refresh() {
        var args = ["advisor", "--language", app.language, "--need", need.rawValue, "--goal", goal]
        let ids = runs.trimmingCharacters(in: .whitespacesAndNewlines)
        if !ids.isEmpty { args += ["--runs", ids] }
        if !p95.isEmpty { args += ["--max-p95", p95.replacingOccurrences(of: ",", with: ".")] }
        let keys = ["tokens-per-day", "input-share", "electricity", "api-input", "api-output", "purchase", "watts", "tps"]
        for i in 0..<(manual ? 8 : 6) {
            guard let value = Double(inputs[i].replacingOccurrences(of: ",", with: ".")), value.isFinite else {
                app.notice = adviceText("请检查成本参数。", "Check cost inputs.", "費用の入力を確認してください。", "비용 입력을 확인하세요.")
                return
            }
            args += ["--" + keys[i], String(value)]
        }
        let request = args
        app.perform {
            report = try await app.cli.query(AdvisorReport.self, at: app.executable, args: request)
            limit = 20
        }
    }

    private var costPanel: some View {
        Panel(adviceText("本地电费与 API 成本", "Electricity vs API", "電気料金と API 費用", "전기료와 API 비용"), icon: "bolt.circle") {
            DisclosureGroup(adviceText("费用参数（同一货币）", "Prices in one currency", "同一通貨で入力", "같은 통화로 입력"), isExpanded: $expanded) {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 158))], alignment: .leading, spacing: 12) {
                    input(0, adviceText("每日 token 总量", "Total tokens/day", "1 日の総トークン数", "일일 총 토큰 수"))
                    input(1, adviceText("输入占比 0–<1", "Input share [0,1)", "入力比率 [0,1)", "입력 비율 [0,1)"))
                    input(2, adviceText("每 kWh 电费", "Price per kWh", "kWh 単価", "kWh당 요금"))
                    input(3, adviceText("API 输入 / 百万", "API in / 1M", "API 入力 / 100 万", "API 입력 / 백만"))
                    input(4, adviceText("API 输出 / 百万", "API out / 1M", "API 出力 / 100 万", "API 출력 / 백만"))
                    input(5, adviceText("购机成本", "Purchase price", "購入費用", "구매 비용"))
                    if manual {
                        input(6, "W")
                        input(7, adviceText("端到端输出 token/s", "End-to-end output token/s", "実効出力 token/s", "실효 출력 token/s"))
                    }
                }
            }
            HStack {
                Toggle(adviceText("手动输入功耗和速度", "Use manual watts and speed", "電力と速度を手入力", "전력 및 속도 직접 입력"), isOn: $manual)
                    .onChange(of: manual) { enabled in if enabled { expanded = true } }
                Spacer()
                Button(tr("计算", "Calculate"), action: refresh)
            }
            Text(adviceText("默认价格仅为示例。未手填时使用最近的合格功耗测量。", "Example prices. Automatic mode uses the latest eligible power measurement.",
                            "価格は一例です。自動モードは最新の有効な電力測定を使用します。", "가격은 예시입니다. 자동 모드는 최근 유효 전력 측정을 사용합니다."))
                .font(.caption).foregroundStyle(.secondary)
            if let costs = report?.costs { priceSummary(costs) }
        }
    }

    private func input(_ index: Int, _ title: String) -> some View {
        VStack(alignment: .leading) {
            Text(title).font(.caption)
            TextField(title, text: $inputs[index]).textFieldStyle(.roundedBorder)
        }
    }

    @ViewBuilder private func priceSummary(_ costs: AdvisorReport.Costs) -> some View {
        Grid(alignment: .leading, horizontalSpacing: 24, verticalSpacing: 6) {
            GridRow {
                Text("")
                Text(adviceText("每百万", "Per 1M", "100 万ごと", "백만당"))
                Text(adviceText("月均", "Monthly", "月平均", "월평균"))
                Text(adviceText("全年", "Annual", "年間", "연간"))
            }.foregroundStyle(.secondary)
            GridRow {
                Text("API")
                Text(advisorAmount(costs.api.perMillion))
                Text(advisorAmount(costs.api.monthly))
                Text(advisorAmount(costs.api.annual))
            }
            GridRow {
                Text(tr("本地", "Local"))
                Text(advisorAmount(costs.local?.perMillion))
                Text(advisorAmount(costs.local?.monthly))
                Text(advisorAmount(costs.local?.annual))
            }
        }.monospacedDigit()
        HStack {
            Metric("token/J", advisorAmount(costs.tokensPerJoule))
            Metric(adviceText("小时/天", "Hours/day", "時間/日", "시간/일"), advisorAmount(costs.hoursPerDay))
            Metric(adviceText("年节省", "Saved/year", "年間節約額", "연간 절감액"), advisorAmount(costs.annualSavings))
            Metric(adviceText("回本天数", "Break-even days", "回収日数", "회수 일수"), advisorAmount(costs.breakEvenDays))
        }
        if let source = costs.source {
            Text([source, costs.model, costs.run].compactMap { $0 }.joined(separator: " · ")).font(.caption).textSelection(.enabled)
        }
        if let hours = costs.hoursPerDay, hours > 24 {
            Text(adviceText("当前速度无法完成每日用量。", "Daily load exceeds measured capacity.",
                            "1 日の処理能力を超えます。", "일일 처리 용량을 초과합니다.")).foregroundStyle(.orange)
        }
    }

    private func results(_ data: AdvisorReport) -> some View {
        let count = [data.choices.count, data.models.count, data.tradeoffs.count, data.timeline.count][view]
        return Panel(adviceText("对照结果", "Comparisons", "比較結果", "비교 결과"), icon: "chart.xyaxis.line") {
            Picker("", selection: $view) {
                Text(title).tag(0)
                Text(advisorName(data.need)).tag(1)
                Text(adviceText("量化与 KV", "Weights & KV", "重みと KV", "가중치 및 KV")).tag(2)
                Text(adviceText("AI 时光机", "AI time machine", "AI タイムマシン", "AI 타임머신")).tag(3)
            }.pickerStyle(.segmented)
            if count == 0 {
                Text(adviceText("缺少匹配的完整记录。尝试准备参数扫描，或选择可比的历史记录。", "No matching complete rows. Prepare a sweep or select comparable history.",
                                "一致する記録がありません。測定を準備するか、比較可能な履歴を選択してください。", "일치하는 기록이 없습니다. 스윕을 준비하거나 비교할 기록을 선택하세요."))
                    .foregroundStyle(.secondary)
            } else if view == 0 {
                ForEach(Array(data.choices.prefix(limit))) { item in choice(item) }
            } else if view == 1 {
                ForEach(Array(data.models.prefix(limit))) { item in
                    Divider()
                    HStack {
                        if item.recommended { Image(systemName: "star.fill").foregroundStyle(.teal) }
                        Text([item.model, item.quantization, item.kv ?? "", labTitle(item.suite)].joined(separator: " · ")).bold()
                        Spacer()
                        Text(String(format: "%.1f%%", item.accuracy * 100))
                    }
                    Text("\(item.context) ctx · n=\(item.cases) · \(item.cohort) · \(item.run.prefix(8))")
                        .font(.caption).foregroundStyle(.secondary)
                }
            } else {
                ForEach(Array((view == 2 ? data.tradeoffs : data.timeline).prefix(limit))) { pair in comparison(pair) }
            }
            if count > limit {
                Button(adviceText("显示更多", "Show more", "さらに表示", "더 보기")) { limit += 20 }
            }
        }
    }

    private func pointView(_ point: AdvisorReport.Point, selected: Int, peak: Double) -> some View {
        let accent: Color = point.value == selected ? .teal : .secondary
        return HStack {
            Text(String(point.value)).frame(width: 60, alignment: .leading)
            ProgressView(value: point.throughputTps, total: peak).tint(accent)
            Text(rate(point.throughputTps))
            Text("P95 \(seconds(point.p95S))")
        }.monospacedDigit().opacity(point.eligible ? 1.0 : 0.55)
    }

    private func choice(_ row: AdvisorReport.Choice) -> some View {
        let peak: Double = row.points.map(\.throughputTps).max() ?? 1
        let heading: String = "\(advisorName(row.axis)) · \(row.value)"
        let model: String = "\(row.model) · \(row.backend) · \(row.context) ctx"
        let fields: [String?] = [row.quantization, row.kv, "batch \(row.batch)", String(row.run.prefix(8))]
        let caption: String = fields.compactMap { $0 }.joined(separator: " · ")
        return VStack(alignment: .leading, spacing: 6) {
            Divider()
            HStack {
                Text(heading).bold()
                Spacer()
                Text(model)
            }
            Text(caption).font(.caption).foregroundStyle(.secondary)
            ForEach(row.points) { point in
                pointView(point, selected: row.value, peak: peak)
            }
        }
    }

    private func comparison(_ row: AdvisorReport.Comparison) -> some View {
        let delta = row.metric == "accuracy" ? advisorAmount(row.difference * 100) + " pp" : advisorAmount(row.deltaPct) + "%"
        let comparisonLine: String = "\(row.metric) · \(advisorAmount(row.before)) → \(advisorAmount(row.after))"
        let dates: String = "\(row.fromDate.prefix(10)) \(row.fromRun.prefix(8)) → \(row.toDate.prefix(10)) \(row.toRun.prefix(8)) · \(row.context) ctx"
        let stats: String = "n=\(row.pairs) · ↑\(row.positive) ↓\(row.negative) =\(row.ties) · p=\(advisorAmount(row.p)) · Holm p=\(advisorAmount(row.adjustedP))"
        return VStack(alignment: .leading, spacing: 5) {
            Divider()
            Text([advisorName(row.axis), row.model, row.backend, labTitle(row.suite)].joined(separator: " · ")).bold()
            Text(row.fromVersion + " → " + row.toVersion)
            HStack {
                Text(comparisonLine)
                Text(delta).bold()
                Spacer()
                if row.regression {
                    Text(adviceText("显著下降", "Significant drop", "有意な低下", "유의한 감소")).foregroundStyle(.red)
                } else if row.watch {
                    Text(adviceText("建议复测", "Retest", "再測定", "재검사")).foregroundStyle(.orange)
                }
            }.monospacedDigit()
            Text(dates)
            Text(stats)
            if let saved = row.savedGib, saved != 0 {
                Text(adviceText("节省", "Saved", "節約量", "절감량") + " " + advisorAmount(saved) + " GiB")
            }
        }.textSelection(.enabled)
    }
}
