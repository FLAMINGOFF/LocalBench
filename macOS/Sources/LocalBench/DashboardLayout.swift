import BenchCore
import SwiftUI

enum HomeTile: String, CaseIterable, Identifiable {
    case device, meters, routes, guide, activity, library, recommendations, discovery, trends
    var id: String { rawValue }
    var title: String {
        switch self {
        case .meters: return quickText("实时负载", "Live utilization", "リアルタイム負荷", "실시간 부하")
        case .activity: return quickText("近期变化", "Recent activity", "最近の変化", "최근 활동")
        case .device: return tr("设备资源", "Device resources")
        case .guide: return tr("从这里开始", "Start here")
        case .routes: return tr("快速入口", "Quick actions")
        case .library: return tr("收藏与预设", "Favorites and presets")
        case .recommendations: return tr("模型推荐", "Model recommendations")
        case .discovery: return tr("模型发现", "Model discovery")
        case .trends: return tr("最近趋势", "Recent trend")
        }
    }

    static func ordered(_ value: String) -> [HomeTile] {
        let saved = value.components(separatedBy: ",").compactMap(HomeTile.init(rawValue:))
        var seen = Set<HomeTile>()
        return (saved + allCases).filter { seen.insert($0).inserted }
    }

    static func hidden(_ value: String) -> Set<HomeTile> {
        Set(value.components(separatedBy: ",").compactMap(HomeTile.init(rawValue:)))
    }
}

@MainActor
struct DashboardLayout: View {
    @EnvironmentObject private var app: Workspace
    @Binding var order: String
    @Binding var hidden: String
    private var sections: [HomeTile] { HomeTile.ordered(order) }

    private func move(_ tile: HomeTile, to target: HomeTile) {
        var tiles = sections
        guard let i = tiles.firstIndex(of: tile), let j = tiles.firstIndex(of: target) else { return }
        let item = tiles.remove(at: i)
        tiles.insert(item, at: j)
        order = tiles.map(\.rawValue).joined(separator: ",")
    }

    private func visible(_ tile: HomeTile) -> Binding<Bool> {
        Binding(get: { !HomeTile.hidden(hidden).contains(tile) }, set: { enabled in
            var values = HomeTile.hidden(hidden)
            if enabled { values.remove(tile) } else { values.insert(tile) }
            if tile == .guide && enabled {
                app.showGuide = true
                UserDefaults.standard.set(false, forKey: "guideViewed")
            }
            hidden = values.map(\.rawValue).sorted().joined(separator: ",")
        })
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text(tr("首页布局", "Dashboard layout")).font(.headline)
                Spacer()
                Button(tr("重置", "Reset")) { order = ""; hidden = "" }
            }
            ForEach(sections) { tile in
                HStack {
                    Image(systemName: "line.3.horizontal").foregroundStyle(.secondary)
                        .draggable("tile:" + tile.rawValue).accessibilityHidden(true)
                    Toggle(tile.title, isOn: visible(tile))
                    Spacer()
                    arrow(tile, direction: -1)
                    arrow(tile, direction: 1)
                }
                .contentShape(Rectangle())
                .dropDestination(for: String.self) { items, _ in
                    guard let key = items.first, key.hasPrefix("tile:"),
                          let source = HomeTile(rawValue: String(key.dropFirst(5))) else { return false }
                    move(source, to: tile)
                    return true
                }
            }
            Text(tr("拖动调整顺序。推荐和趋势在有数据时显示。", "Drag to reorder. Recommendations and trends appear when available."))
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }.padding(18).frame(width: 330)
    }

    private func arrow(_ tile: HomeTile, direction: Int) -> some View {
        let index = (sections.firstIndex(of: tile) ?? 0) + direction
        return Button {
            if sections.indices.contains(index) { move(tile, to: sections[index]) }
        } label: {
            Image(systemName: direction < 0 ? "arrow.up" : "arrow.down")
        }.disabled(!sections.indices.contains(index))
        .accessibilityLabel(tile.title + " · " + (direction < 0 ? tr("上移", "Move up") : tr("下移", "Move down")))
    }
}
