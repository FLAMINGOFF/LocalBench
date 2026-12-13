import BenchCore
import SwiftUI

@MainActor
struct HomePage: View {
    @EnvironmentObject var app: Workspace

    @AppStorage("dashboardOrder") private var order = ""
    @AppStorage("dashboardHidden") private var hidden = ""
    @AppStorage("expertMode") private var expert = false
    @AppStorage("liveMonitor") private var live = true
    @State private var customize = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                HStack {
                    Text(quickText("工作台", "Dashboard", "ダッシュボード", "대시보드"))
                        .font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                    Spacer()
                    if let update = app.update, let url = update.releaseURL {
                        Link(tr("新版本 ", "Update ") + update.tagName, destination: url)
                    }
                    Picker(quickText("工作模式", "Workspace mode", "表示モード", "표시 모드"), selection: $expert) {
                        Text(quickText("简洁", "Simple", "シンプル", "간단")).tag(false)
                        Text(quickText("专家", "Expert", "詳細", "전문가")).tag(true)
                    }.pickerStyle(.segmented).labelsHidden().frame(width: 155)
                    MonitorButton()
                    Button {
                        customize.toggle()
                    } label: {
                        Label(tr("自定义", "Customize"), systemImage: "slider.horizontal.3")
                    }.popover(isPresented: $customize) {
                        DashboardLayout(order: $order, hidden: $hidden)
                    }
                    Button { app.page = .preferences } label: {
                        Label(tr("设置与诊断", "Settings & diagnostics"), systemImage: "gearshape").labelStyle(.iconOnly)
                    }
                }
                ForEach(HomeTile.ordered(order)) { tile in
                    if !HomeTile.hidden(hidden).contains(tile) { section(tile) }
                }
            }.padding(24).disabled(app.busy)
        }
    }

    @ViewBuilder
    private func section(_ tile: HomeTile) -> some View {
        switch tile {
        case .device:
            DashboardHero()
            if expert { resources }
        case .meters:
            if live { DeviceMeters(monitor: app.dashboardMonitor) }
        case .activity: ActivityTile()
        case .routes:
            HStack(spacing: 12) {
                route(tr("评测实验室", "Benchmark Lab"), tr("批量、专项与对比", "Batch runs and comparisons"), "testtube.2") { app.page = .lab }
                if expert {
                    route(tr("经典测试", "Classic test"), tr("预检、长文与排程", "Preflight and scheduling"), "checklist") { app.page = .plan }
                }
                route(tr("优化建议", "Optimization"), quickText("自动调优与成本", "Tuning and costs", "自動調整と費用", "최적화 및 비용"), "slider.horizontal.3") {
                    app.toolbox = .advisor
                    app.page = .toolbox
                }
                route(tr("AI 体检", "AI checkup"), tr("容量、芯片与趋势", "Capacity and trends"), "stethoscope") { app.page = .hardware }
            }
        case .guide:
            if app.showGuide { guide }
        case .library: LibraryPanel()
        case .recommendations:
            if let suggestions = app.insights?.recommendations, !suggestions.isEmpty {
                recommendations(suggestions)
            }
        case .discovery: DiscoveryPanel()
        case .trends:
            if let history = app.insights?.trends.first {
                Panel(tr("最近趋势 · ", "Recent trend · ") + history.model, icon: "chart.line.uptrend.xyaxis") {
                    TrendView(trend: history)
                }
            }
        }
    }

    private var resources: some View {
        HStack(spacing: 12) {
            Metric(tr("可用内存", "Available"), memory(app.device?.available))
            Metric(tr("评测预算", "Test budget"), gib(app.insights?.budgetGib))
            Metric(tr("Metal 建议值", "Metal limit"), memory(app.device?.metal))
            Metric(quickText("剩余存储", "Disk free", "空き容量", "여유 공간"), memory(app.device?.diskFree))
        }.padding(16).background(.secondary.opacity(0.06), in: RoundedRectangle(cornerRadius: 14))
    }

    private var guide: some View {
        Panel(tr("从这里开始", "Start here"), icon: "sparkles") {
            Text(quickText("先测试本机硬件，再选择已安装的模型。没有模型时，可以用合成回放熟悉报告。",
                           "Start with a hardware test, then choose an installed model. Explore a synthetic report without a model.",
                           "まずハードウェアを診断し、モデルを選びます。モデルなしでもデモを試せます。",
                           "하드웨어 진단 후 설치된 모델을 선택하세요. 모델 없이도 합성 보고서를 볼 수 있습니다."))
                .foregroundStyle(.secondary)
            HStack {
                Button(tr("体验合成回放", "Try synthetic replay")) {
                    app.selectLab(.demo)
                    app.startLab()
                }.buttonStyle(.borderedProminent)
                Button(tr("检测一次", "Scan once")) { app.discover() }
                Menu(tr("选择模型入口", "Choose backend")) {
                    ForEach(LabBackend.allCases.filter { $0 != .demo }) { item in
                        Button(item.title) { app.selectLab(item) }
                    }
                }.fixedSize()
                Spacer()
                Button(tr("关闭引导", "Dismiss guide")) {
                    app.showGuide = false
                    UserDefaults.standard.set(true, forKey: "guideViewed")
                }.buttonStyle(.link)
            }
        }
    }

    private func route(_ title: String, _ detail: String, _ icon: String,
                       action: @escaping () -> Void) -> some View {
        Button(action: action) {
            VStack(alignment: .leading, spacing: 7) {
                HStack {
                    Image(systemName: icon).foregroundStyle(.teal)
                    Text(title).font(.headline)
                    Spacer()
                    Image(systemName: "chevron.right").font(.caption)
                }
                Text(detail).foregroundStyle(.secondary).font(.callout)
            }
            .padding(15).frame(maxWidth: .infinity, minHeight: 82, alignment: .leading)
            .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 12))
            .contentShape(Rectangle())
        }.buttonStyle(.plain)
    }

    private func recommendations(_ suggestions: [Insights.Recommendation]) -> some View {
        Panel(tr("本机模型建议", "Recommendations"), icon: "lightbulb") {
            ForEach(suggestions.prefix(6)) { item in
                HStack(spacing: 12) {
                    VStack(alignment: .leading, spacing: 5) {
                        Text(item.model).font(.headline).lineLimit(1).truncationMode(.middle)
                        Text([labBackend(item.backend), item.quantization, provenance(item.source)]
                             .joined(separator: " · ")).font(.caption).foregroundStyle(.secondary)
                        Text(item.reason).font(.callout).textSelection(.enabled)
                    }
                    Spacer()
                    VStack(alignment: .trailing) {
                        if let speed = item.generationTps { Text(rate(speed)).monospacedDigit() }
                        if let size = item.weightsGib { Text(gib(size)).font(.caption) }
                    }
                    if item.fit == "blocked" {
                        Text(tr("超出预算", "Over budget")).foregroundStyle(.orange)
                    } else if let backend = LabBackend(rawValue: item.backend) {
                        Button(tr("选择", "Select")) {
                            let local = app.models.first {
                                $0.backend == item.backend && ($0.name == item.model || $0.name.hasSuffix("/" + item.model))
                            }
                            let file = backend == .mlx || backend == .gguf
                            app.selectLab(backend, model: local?.name ?? (file ? nil : item.model))
                        }
                    }
                }
            }
            Text(tr("估算仅用于初筛。缺少实测时不推断速度，模型不会自动下载。", "Estimates are for screening. No speed is inferred without measurements. Models are never downloaded automatically."))
                .font(.caption).foregroundStyle(.secondary)
        }
    }
}

@MainActor
struct DiscoveryPanel: View {
    @EnvironmentObject var app: Workspace
    @AppStorage("discoverServices") private var automatic = false

    var body: some View {
        Panel(tr("本地模型与服务", "Local models & services"), icon: "externaldrive.connected.to.line.below") {
            HStack {
                Toggle(tr("启动时自动发现本机服务", "Discover local services on launch"), isOn: $automatic)
                    .onChange(of: automatic) { value in if value { app.discover() } }
                Spacer()
                Button(tr("检测一次", "Scan once")) { app.discover() }
            }
            Text(tr("检测只查询默认回环端口和本地模型清单，不加载权重。", "Scan default loopback ports and local model lists without loading weights."))
                .font(.caption).foregroundStyle(.secondary)
            if app.discovered.isEmpty {
                if app.models.isEmpty {
                    Text(tr("尚未发现模型。可手动选择 MLX 目录或 GGUF 文件，也可以检测本机兼容服务。", "No models found. Choose an MLX directory or GGUF file, or scan local services."))
                } else {
                    ForEach(app.models, id: \.name) { item in
                        if let source = LabBackend(rawValue: item.backend ?? "") {
                            Button(source.title + " · " + item.name) { app.selectLab(source, model: item.name) }
                                .buttonStyle(.link).lineLimit(1).truncationMode(.middle)
                        }
                    }
                }
            }
            ForEach(app.discovered) { result in
                if let source = LabBackend(rawValue: result.backend) {
                    HStack {
                        Image(systemName: result.error == nil ? "checkmark.circle" : "minus.circle")
                            .foregroundStyle(result.error == nil ? Color.teal : Color.secondary)
                        Text(source.title).font(.headline)
                        if let url = result.url { Text(url).font(.caption.monospaced()).foregroundStyle(.secondary) }
                        Spacer()
                        if result.models.isEmpty {
                            Button(tr("手动设置", "Set up manually")) { app.selectLab(source, url: result.url) }
                        } else {
                            Menu(tr("选择模型（\(result.models.count)）", "Select model (\(result.models.count))")) {
                                ForEach(result.models, id: \.self) { name in
                                    Button(name) { app.selectLab(source, model: name, url: result.url) }
                                }
                            }.fixedSize()
                        }
                    }
                    if let error = result.error, !error.isEmpty {
                        Text(error).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                    }
                }
            }
        }
    }
}

@MainActor
struct PresetButton: View {
    @EnvironmentObject var app: Workspace
    let lab: Bool
    @State private var showing = false
    @State private var name = ""

    var body: some View {
        Button { showing = true } label: {
            Label(tr("保存预设", "Save preset"), systemImage: "bookmark")
        }
        .disabled(lab ? app.labDraft.issue != nil : !app.draft.valid)
        .popover(isPresented: $showing) {
            VStack(alignment: .leading, spacing: 12) {
                Text(tr("保存到本机", "Save locally")).font(.headline)
                TextField(tr("预设名称", "Preset name"), text: $name).textFieldStyle(.roundedBorder)
                Text(tr("预设包含本地模型与题集路径。恢复后可修改，需手动开始。", "Presets include local model and dataset paths. You can edit them before starting a run."))
                    .font(.caption).foregroundStyle(.secondary)
                HStack {
                    Spacer()
                    Button(tr("取消", "Cancel")) { showing = false }
                    Button(tr("保存", "Save")) {
                        let preset = SavedPlan(name: name.trimmingCharacters(in: .whitespacesAndNewlines),
                                               lab: lab ? app.labDraft : nil, classic: lab ? nil : app.draft)
                        app.library.plans.insert(preset, at: 0)
                        showing = false
                        name = ""
                    }.disabled(name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    .keyboardShortcut(.defaultAction)
                }
            }.padding().frame(width: 330)
        }
    }
}

@MainActor
private struct LibraryPanel: View {
    @EnvironmentObject var app: Workspace
    var body: some View {
        if !app.library.plans.isEmpty || !app.library.favorites.isEmpty {
            Panel(tr("收藏与预设", "Favorites & presets"), icon: "star") {
                ForEach(app.library.favorites) { item in
                    HStack {
                        Image(systemName: "star.fill").foregroundStyle(.orange)
                        Text(item.backend.title)
                        Text(item.model).lineLimit(1).truncationMode(.middle)
                        Spacer()
                        Button(tr("使用模型", "Use model")) { app.selectLab(item.backend, model: item.model, url: item.endpoint) }
                        Button(tr("移除", "Remove")) { app.library.favorites.removeAll { $0.id == item.id } }
                    }
                }
                ForEach(app.library.plans) { saved in
                    HStack {
                        Image(systemName: "bookmark.fill").foregroundStyle(.teal)
                        Text(saved.name).font(.headline)
                        Text(saved.lab == nil ? tr("经典测试", "Classic test") : tr("评测实验室", "Benchmark Lab")).foregroundStyle(.secondary)
                        Spacer()
                        Button(tr("载入预设", "Load preset")) { app.restore(saved) }
                        Button(tr("移除", "Remove")) { app.library.plans.removeAll { $0.id == saved.id } }
                    }
                }
            }
        }
    }
}
