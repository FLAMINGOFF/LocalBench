import BenchCore
import SwiftUI

@MainActor
struct LabHistoryPage: View {
    @EnvironmentObject private var app: Workspace
    @State private var search = ""
    @State private var status = ""
    @State private var backend = ""
    @State private var archived = false
    @State private var hideDemo = false
    @State private var selected = [String]()
    @State private var pendingDelete = [String]()

    private var matches: [LabHistory] {
        app.labHistory.filter { item in
            guard (item.archived == true) == archived, !(hideDemo && item.synthetic),
                  status.isEmpty || item.status == status,
                  backend.isEmpty || item.backend == backend else { return false }
            if search.isEmpty { return true }
            let names = [item.run, item.created, item.backend, labBackend(item.backend), label(item.status)]
            let content = names + item.models + item.suites + item.suites.map(labTitle)
            return content.joined(separator: " ").localizedCaseInsensitiveContains(search)
        }
    }

    private var explanation: String? {
        guard selected.count <= 16 else { return tr("一次最多对比 16 次运行", "Compare up to 16 runs") }
        guard selected.count >= 2 else { return tr("选择两条或更多记录进行对比", "Select two or more runs to compare") }
        let modes = app.labHistory.filter { selected.contains($0.run) }.map(\.synthetic)
        if Set(modes).count > 1 {
            return tr("请分开对比合成和实测记录", "Compare synthetic and real results separately")
        }
        return nil
    }

    var body: some View {
        let rows = matches
        VStack(alignment: .leading, spacing: 12) {
            filters
            selectionBar(rows)
            Divider()
            if rows.isEmpty {
                empty
            } else {
                ScrollView {
                    LazyVStack(spacing: 9) {
                        ForEach(rows) { item in
                            LabHistoryRow(item: item, selected: binding(item.run))
                        }
                    }
                }
            }
            if !selected.isEmpty { actions }
        }
        .padding(22).disabled(app.busy)
        .onChange(of: archived) { _ in selected = [] }
        .alert(tr("永久删除所选记录？", "Permanently delete these runs?"), isPresented: Binding(
            get: { !pendingDelete.isEmpty }, set: { _ in }
        )) {
            Button(tr("取消", "Cancel"), role: .cancel) { pendingDelete = [] }
            Button(tr("永久删除", "Delete permanently"), role: .destructive) {
                app.manageLab(.delete, runs: pendingDelete)
                pendingDelete = []
                selected = []
            }
        } message: {
            Text(tr("将删除 \(pendingDelete.count) 条历史及其恢复数据，包括筛选后隐藏的已选项。此操作无法撤销。",
                    "This removes \(pendingDelete.count) runs and their resume data, including selections hidden by filters. This cannot be undone."))
        }
    }

    private func binding(_ run: String) -> Binding<Bool> {
        Binding(get: { selected.contains(run) }, set: { enabled in
            selected.removeAll { $0 == run }
            if enabled { selected.append(run) }
        })
    }

    private var filters: some View {
        VStack(spacing: 12) {
            HStack {
                TextField(tr("搜索名称、套件、日期或运行编号", "Search name, suite, date or run ID"), text: $search)
                    .textFieldStyle(.roundedBorder)
                Button(tr("打开 JSON", "Open JSON")) { app.loadLabReport() }
                Button { app.refreshLabHistory() } label: {
                    Label(tr("刷新", "Refresh"), systemImage: "arrow.clockwise").labelStyle(.iconOnly)
                }
            }
            HStack {
                Picker(tr("视图", "View"), selection: $archived) {
                    Text(tr("历史", "History")).tag(false)
                    Text(tr("归档", "Archived")).tag(true)
                }.pickerStyle(.segmented).labelsHidden().frame(width: 165)
                Picker(tr("入口", "Backend"), selection: $backend) {
                    Text(tr("全部入口", "All backends")).tag("")
                    ForEach(Set(app.labHistory.map(\.backend)).sorted(), id: \.self) { name in
                        Text(labBackend(name)).tag(name)
                    }
                }.labelsHidden()
                Picker(tr("状态", "Status"), selection: $status) {
                    Text(tr("全部状态", "All states")).tag("")
                    ForEach(Set(app.labHistory.map(\.status)).sorted(), id: \.self) { name in
                        Text(label(name)).tag(name)
                    }
                }.labelsHidden()
                Toggle(tr("隐藏合成数据", "Hide synthetic data"), isOn: $hideDemo)
            }
        }
    }

    private func selectionBar(_ rows: [LabHistory]) -> some View {
        HStack {
            Button(tr("全选当前结果", "Select visible")) {
                let visible = rows.map(\.run)
                selected = selected.filter { !visible.contains($0) } + visible
            }.disabled(rows.isEmpty)
            Button(tr("清空选择", "Clear selection")) { selected = [] }.disabled(selected.isEmpty)
            Spacer()
            Text(tr("\(rows.count) 条记录", "\(rows.count) results")).foregroundStyle(.secondary)
        }
    }

    private var actions: some View {
        VStack(alignment: .leading, spacing: 8) {
            Divider()
            HStack {
                Text(tr("已选 \(selected.count) 条", "\(selected.count) selected")).font(.headline)
                Spacer()
                Button(archived ? tr("恢复", "Restore") : tr("归档", "Archive")) {
                    app.manageLab(archived ? .restore : .archive, runs: selected)
                    selected = []
                }
                Button(tr("删除", "Delete"), role: .destructive) { pendingDelete = selected }
                Button(tr("对比运行", "Compare runs")) { app.compareLab(selected) }
                    .buttonStyle(.borderedProminent).disabled(explanation != nil)
            }
            Text(explanation ?? tr("按勾选顺序对比同一设备的结果。搜索时保留已选记录。",
                                    "Compares runs on the same device in selection order. Searching keeps selections."))
                .font(.caption).foregroundStyle(.secondary)
        }
    }

    private var empty: some View {
        VStack(spacing: 12) {
            Image(systemName: "tray").font(.largeTitle).foregroundStyle(.teal)
            Text(tr("没有匹配的实验室记录", "No matching Lab runs")).font(.headline)
            Text(tr("实验室与经典测试的历史分别保存。", "Lab and Classic histories are stored separately."))
                .foregroundStyle(.secondary)
            Button(tr("新建评测", "New run")) { app.labTab = .setup }
        }.frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

@MainActor
private struct LabHistoryRow: View {
    @EnvironmentObject private var app: Workspace
    let item: LabHistory
    @Binding var selected: Bool

    var body: some View {
        HStack(spacing: 12) {
            Toggle(item.run, isOn: $selected).labelsHidden()
            Button { app.showLabReport(item.run) } label: {
                HStack(spacing: 14) {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(item.models.joined(separator: " · "))
                            .font(.headline).lineLimit(2).truncationMode(.middle)
                        Text(item.suites.map(labTitle).joined(separator: " · "))
                            .foregroundStyle(.secondary).lineLimit(2)
                        Text(labBackend(item.backend) + " · " + labDate(item.created))
                            .font(.caption).foregroundStyle(item.synthetic ? Color.orange : Color.secondary)
                    }
                    Spacer()
                    Text(label(item.status))
                    Image(systemName: "chevron.right").foregroundStyle(.secondary)
                }.contentShape(Rectangle())
            }.buttonStyle(.plain).help(item.run)
        }
        .padding(14)
        .background(selected ? Color.teal.opacity(0.12) : Color(nsColor: .controlBackgroundColor),
                    in: RoundedRectangle(cornerRadius: 12))
    }
}
