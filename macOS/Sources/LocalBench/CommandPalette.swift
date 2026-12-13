import BenchCore
import SwiftUI

func quickText(_ zh: String, _ en: String, _ ja: String, _ ko: String) -> String {
    switch UserDefaults.standard.string(forKey: "appLanguage") {
    case "ja": return ja
    case "ko": return ko
    default: return tr(zh, en)
    }
}

var paletteTitle: String {
    quickText("快捷搜索", "Command palette", "コマンドパレット", "명령 팔레트")
}

private struct PaletteItem: Identifiable {
    let id: String
    let title: String
    let detail: String
    let icon: String
    let keywords: String
    let open: () -> Void
}

@MainActor
struct CommandPalette: View {
    @EnvironmentObject private var app: Workspace
    @FocusState private var typing: Bool
    @State private var query = ""
    @State private var index = 0
    @State private var items = [PaletteItem]()

    private var matches: [PaletteItem] {
        let words = query.split(whereSeparator: { $0.isWhitespace }).map(String.init)
        if words.isEmpty { return items }
        return items.filter { item in
            let text = [item.title, item.detail, item.keywords].joined(separator: " ")
            return words.allSatisfy { text.localizedStandardContains($0) }
        }
    }

    var body: some View {
        let results = matches
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Image(systemName: "magnifyingglass").foregroundStyle(.teal)
                TextField(quickText("搜索页面、模型、预设或运行编号", "Search pages, models, presets or run IDs",
                                    "ページ、モデル、プリセット、実行 ID を検索", "페이지, 모델, 프리셋 또는 실행 ID 검색"),
                          text: $query)
                    .textFieldStyle(.plain).focused($typing)
                    .onSubmit { if results.indices.contains(index) { choose(results[index]) } }
                    .onChange(of: query) { _ in index = 0 }
                Button { app.showPalette = false } label: {
                    Label(tr("关闭", "Close"), systemImage: "xmark.circle.fill").labelStyle(.iconOnly)
                }.buttonStyle(.plain).foregroundStyle(.secondary).keyboardShortcut(.cancelAction)
            }.font(.title3).padding(18)
            Divider()
            if results.isEmpty {
                Text(quickText("没有匹配项", "No matches", "一致する項目がありません", "일치하는 항목 없음"))
                    .foregroundStyle(.secondary).frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                list(results)
            }
            Divider()
            HStack {
                Text(quickText("↑↓ 选择　↩ 打开　Esc 关闭", "↑↓ Select    ↩ Open    Esc Close",
                               "↑↓ 選択　↩ 開く　Esc 閉じる", "↑↓ 선택　↩ 열기　Esc 닫기"))
                Spacer()
                Text(String(results.count)).monospacedDigit()
            }.font(.caption).foregroundStyle(.secondary).padding(12)
        }
        .frame(width: 610, height: 450)
        .onAppear { items = catalog(); typing = true }
        .onMoveCommand { direction in
            if direction == .down { index = min(index + 1, max(0, results.count - 1)) }
            if direction == .up { index = max(index - 1, 0) }
        }
        .onExitCommand { app.showPalette = false }
    }

    private func list(_ results: [PaletteItem]) -> some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(spacing: 3) {
                    ForEach(results.indices, id: \.self) { position in
                        row(results[position], selected: position == index).id(position)
                    }
                }.padding(8)
            }
            .onChange(of: index) { next in proxy.scrollTo(next) }
            .onChange(of: query) { _ in proxy.scrollTo(0, anchor: .top) }
        }
    }

    private func row(_ item: PaletteItem, selected: Bool) -> some View {
        Button { choose(item) } label: {
            HStack(spacing: 14) {
                Image(systemName: item.icon).foregroundStyle(.teal).frame(width: 22)
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: item.title).font(.headline).lineLimit(1).truncationMode(.middle)
                    Text(verbatim: item.detail).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                if selected { Image(systemName: "return").foregroundStyle(.secondary) }
            }.padding(10).contentShape(Rectangle())
                .background(selected ? Color.teal.opacity(0.14) : Color.clear, in: RoundedRectangle(cornerRadius: 8))
        }.buttonStyle(.plain)
    }

    private func choose(_ item: PaletteItem) {
        guard !app.busy else { return }
        app.showPalette = false
        item.open()
    }

    private func catalog() -> [PaletteItem] {
        let workspace = app
        let page = quickText("导航", "Navigation", "ナビゲーション", "탐색")
        var rows: [PaletteItem] = []
        func add(_ id: String, _ title: String, _ icon: String, _ detail: String, _ action: @escaping () -> Void) {
            rows.append(PaletteItem(id: id, title: title, detail: detail, icon: icon, keywords: id, open: action))
        }
        add("home", tr("首页", "Home"), "house", page) { workspace.page = .home }
        add("lab", tr("新建评测", "New run"), "testtube.2", page) {
            workspace.labTab = .setup
            workspace.page = .lab
        }
        add("history", tr("本地历史", "Lab history"), "clock", page) {
            workspace.labTab = .history
            workspace.page = .lab
            workspace.refreshLabHistory()
        }
        add("monitor", quickText("切换桌面悬浮窗", "Toggle floating monitor", "モニターを切り替える", "플로팅 모니터 전환"),
            "macwindow.on.rectangle", page) { workspace.toggleMonitor() }
        add("certificate", quickText("核验证书", "Verify certificate", "証明書の検証", "인증서 확인"),
            "checkmark.seal", page) {
            workspace.certificate = nil
            workspace.showCertificate = true
        }
        add("hardware", tr("AI 体检与芯片", "Checkup & chips"), "cpu", page) { workspace.page = .hardware }
        add("plan", tr("测试计划", "Test plan"), "slider.horizontal.3", page) { workspace.page = .plan }
        add("community", tr("社区榜单", "Community"), "trophy", page) {
            workspace.labTab = .community
            workspace.page = .lab
        }
        for tab in ToolboxTab.allCases {
            add("toolbox " + tab.rawValue, tab.title, "wrench.and.screwdriver", tr("工具箱", "Toolbox")) {
                workspace.toolbox = tab
                workspace.page = .toolbox
            }
        }
        add("settings", tr("设置与诊断", "Settings & diagnostics"), "gearshape", page) {
            workspace.page = .preferences
        }
        for saved in workspace.library.plans {
            let destination = saved.lab == nil ? tr("测试计划", "Test plan") : tr("评测实验室", "Benchmark Lab")
            let hint = tr("载入预设", "Load preset") + " · " + destination
            add("preset " + saved.id.uuidString, saved.name, "bookmark", hint) { workspace.restore(saved) }
        }
        for favorite in workspace.library.favorites {
            add("favorite " + favorite.id.uuidString, favorite.model, "star", favorite.backend.title) {
                workspace.selectLab(favorite.backend, model: favorite.model, url: favorite.endpoint)
            }
        }
        for item in workspace.labHistory {
            let prefix = item.archived == true ? tr("归档", "Archived") : tr("评测实验室", "Benchmark Lab")
            let hint = [prefix, labBackend(item.backend), label(item.status), labDate(item.created), String(item.run.prefix(8))]
                .joined(separator: " · ")
            let key = ["report", item.run, item.suites.joined(separator: " "), item.suites.map(labTitle).joined(separator: " ")]
                .joined(separator: " ")
            add(key, item.models.joined(separator: " · "), "chart.bar", hint) {
                workspace.page = .lab
                workspace.showLabReport(item.run)
            }
        }
        for item in workspace.history {
            let name = Preset(rawValue: item.preset)?.title ?? item.preset
            let hint = [tr("经典测试记录", "Classic runs"), label(item.status), item.created, String(item.run.prefix(8))]
                .joined(separator: " · ")
            add("classic " + item.run, name, "doc.text", hint) { workspace.openReport(item.run) }
        }
        return rows
    }
}
