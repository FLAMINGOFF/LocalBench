import BenchCore
import SwiftUI

enum ToolboxTab: String, Identifiable, CaseIterable {
    case advisor, library, review, data
    var id: String { rawValue }

    var title: String {
        switch self {
        case .advisor: return tr("优化建议", "Optimization")
        case .library: return tr("题库与插件", "Task library")
        case .review: return tr("回答复核", "Answer review")
        case .data: return tr("数据工具", "Data tools")
        }
    }
}

@MainActor
struct Toolbox: View {
    @EnvironmentObject private var app: Workspace

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Label(tr("工具箱", "Toolbox"), systemImage: "wrench.and.screwdriver")
                    .font(.title.bold()).accessibilityAddTraits(.isHeader)
                Spacer()
                Picker(tr("工具箱", "Toolbox"), selection: $app.toolbox) {
                    ForEach(ToolboxTab.allCases) { tab in Text(tab.title).tag(tab) }
                }.pickerStyle(.segmented).labelsHidden().frame(maxWidth: 560).disabled(app.busy)
            }.padding(.horizontal, 22).padding(.vertical, 16)
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    switch app.toolbox {
                    case .advisor: AdvisorPanel()
                    case .library: TaskLibrary()
                    case .review: ReviewPanel()
                    case .data: DataTools()
                    }
                }.frame(maxWidth: .infinity, alignment: .leading).padding(22)
            }.id(app.toolbox)
        }
    }
}
