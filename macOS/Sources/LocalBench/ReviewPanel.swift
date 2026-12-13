import AppKit
import BenchCore
import SwiftUI

private struct SavedAnswers: Identifiable, Decodable {
    let run, created, kind: String
    let models: [String]
    let synthetic: Bool
    var id: String { run }
}

private struct ReviewPage: Decodable {
    struct Group: Decodable, Identifiable {
        let key: String
        let answers: [Answer]
        var id: String { key }
    }
    struct Answer: Decodable, Identifiable {
        let key, run, model, suite, prompt, reference, response, verdict, note, status, reason, details: String
        let `case`: String
        let variant: Int?
        let synthetic: Bool
        var id: String { key }
    }
    let count, offset: Int
    let groups: [Group]
}

@MainActor
struct ReviewPanel: View {
    @EnvironmentObject private var app: Workspace
    @State private var inventory: [SavedAnswers] = []
    @State private var selection = Set<String>()
    @State private var page: ReviewPage?
    @State private var search = ""
    @State private var saved: String?
    @State private var editing: ReviewPage.Answer?
    @State private var note = ""
    @State private var verdict = "pass"
    private let limit = 4

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text(tr("仅限本机的答卷", "Private answers")).font(.title2.bold())
            Text(tr("先在测试设置中启用原文留存。选择一个或多个运行后按题对比。人工标记独立保存，不更改原始成绩。", "Enable retention before a run. Compare matching answers across selected runs. Manual reviews leave the original scores intact."))
                .foregroundStyle(.secondary)
            controls
            if let saved { Text(verbatim: saved).textSelection(.enabled) }
            if let page {
                navigation(page)
                ForEach(page.groups) { group in
                    block(group)
                }
                if !page.groups.isEmpty { navigation(page) }
            }
        }
        .disabled(app.busy)
        .onAppear(perform: refresh)
        .sheet(item: $editing) { item in editor(item) }
    }

    private var controls: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Button(tr("刷新", "Refresh"), action: refresh)
                Menu {
                    ForEach(inventory) { run in
                        Toggle(isOn: selected(run.id)) {
                            Text(verbatim: (run.synthetic ? "◌ " : "") + run.models.joined(separator: " · ") +
                                 "   " + String(run.created.prefix(16)) + "   " + String(run.run.prefix(8)))
                        }
                    }
                } label: {
                    Text(tr("选择运行", "Choose runs") + " (\(selection.count)/16)")
                }.disabled(inventory.isEmpty).frame(maxWidth: 260)
                TextField(tr("题号、状态或模型", "Case, status or model"), text: $search)
                    .textFieldStyle(.roundedBorder).onSubmit { if !selection.isEmpty { load(0) } }
                Button(tr("查看回答", "Show answers")) { load(0) }
                    .buttonStyle(.borderedProminent).disabled(selection.isEmpty)
            }
            if inventory.isEmpty && !app.busy { Text(tr("没有已留存的答卷", "No retained answers")).foregroundStyle(.secondary) }
        }
    }

    private func selected(_ run: String) -> Binding<Bool> {
        Binding(get: { selection.contains(run) }, set: { enabled in
            if enabled && selection.count < 16 { selection.insert(run) }
            if !enabled { selection.remove(run) }
            page = nil
            saved = nil
        })
    }

    private func navigation(_ result: ReviewPage) -> some View {
        HStack {
            Button(tr("上一页", "Previous")) { load(max(0, result.offset - limit)) }.disabled(result.offset == 0)
            Text("\(result.count == 0 ? 0 : result.offset + 1)–\(result.offset + result.groups.count) / \(result.count)").monospacedDigit()
            Button(tr("下一页", "Next")) { load(result.offset + limit) }.disabled(result.offset + limit >= result.count)
            Spacer()
            Button(tr("隐藏回答", "Hide answers")) { page = nil }
            Button(tr("导出所选运行的全部原文…", "Export full text of selected runs…"), action: export)
        }
    }

    private func block(_ group: ReviewPage.Group) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            if let item = group.answers.first {
                Label(labTitle(item.suite) + " · " + item.case, systemImage: "text.bubble")
                    .font(.headline).accessibilityAddTraits(.isHeader)
                if item.synthetic { Text(tr("合成回放", "Synthetic replay")).foregroundStyle(.orange) }
                if !item.prompt.isEmpty {
                    DisclosureGroup(tr("题目", "Prompt")) { Text(verbatim: item.prompt).textSelection(.enabled) }
                }
                if !item.reference.isEmpty {
                    Text(tr("参考答案", "Reference answer")).font(.caption).foregroundStyle(.secondary)
                    Text(verbatim: item.reference).textSelection(.enabled)
                }
            }
            ScrollView(.horizontal) {
                LazyHStack(alignment: .top, spacing: 12) {
                    ForEach(group.answers) { answer in
                        answerCard(answer)
                    }
                }.padding(.vertical, 4)
            }
        }.padding(16).background(.background, in: RoundedRectangle(cornerRadius: 14))
    }

    private func answerCard(_ item: ReviewPage.Answer) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(verbatim: item.model).font(.headline).lineLimit(1).truncationMode(.middle)
                Spacer()
                Text(label(item.status)).font(.callout.bold())
            }
            Text(String(item.run.prefix(8)) + (item.variant.map { " · #\($0 + 1)" } ?? "") + " · " + item.reason)
                .font(.caption).foregroundStyle(.secondary)
            Divider()
            Text(verbatim: item.response.isEmpty ? "—" : item.response)
                .textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
            if !item.details.isEmpty {
                DisclosureGroup(tr("判题详情", "Grading details")) {
                    Text(verbatim: item.details).font(.caption.monospaced()).textSelection(.enabled)
                }
            }
            if !item.verdict.isEmpty {
                Text(label(item.verdict) + " · " + item.note).foregroundStyle(.teal).textSelection(.enabled)
            }
            Button(tr("人工复核…", "Review manually…")) {
                note = item.note
                verdict = item.verdict.isEmpty ? "pass" : item.verdict
                editing = item
            }
        }.padding(14).frame(width: 350, alignment: .leading)
            .background(Color.secondary.opacity(0.07), in: RoundedRectangle(cornerRadius: 10))
    }

    private func editor(_ item: ReviewPage.Answer) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(item.model + " · " + item.case).font(.headline)
            Picker(tr("人工判定", "Manual verdict"), selection: $verdict) {
                Text(tr("通过", "Pass")).tag("pass")
                Text(tr("未通过", "Fail")).tag("fail")
                Text(tr("待确认", "Uncertain")).tag("uncertain")
                Text(tr("移除标记", "Clear review")).tag("clear")
            }.pickerStyle(.segmented)
            TextEditor(text: $note).frame(height: 110).disabled(verdict == "clear")
                .accessibilityLabel(tr("复核备注", "Review note"))
            HStack {
                Button(tr("取消", "Cancel")) { editing = nil }.keyboardShortcut(.cancelAction)
                Spacer()
                Button(tr("保存", "Save")) {
                    let flags = ["--mark", item.key, "--verdict", verdict, "--note=" + note]
                    editing = nil
                    load(page?.offset ?? 0, mark: flags)
                }.keyboardShortcut(.defaultAction).disabled(note.unicodeScalars.count > 2000)
            }
        }.padding(20).frame(width: 490)
    }

    private func refresh() {
        page = nil
        app.perform {
            inventory = try await app.cli.query([SavedAnswers].self, at: app.executable, args: ["review-list"])
            selection.formIntersection(Set(inventory.map(\.id)))
        }
    }

    private func load(_ offset: Int, mark: [String] = []) {
        let args = ["review"] + selection.sorted()
        app.perform {
            if !mark.isEmpty { try await app.cli.invoke(app.executable, args: args + mark) }
            page = try await app.cli.query(ReviewPage.self, at: app.executable,
                                          args: args + ["--limit", String(limit), "--offset", String(offset), "--filter=" + search])
        }
    }

    private func export() {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "LocalBench-private-\(UUID().uuidString.prefix(6)).jsonl"
        panel.message = tr("导出全部题目、回答与复核备注，可能包含敏感信息。请选择新文件。", "Includes prompts, answers and notes that may be sensitive. Choose a new file.")
        guard panel.runModal() == .OK, let url = panel.url else { return }
        app.perform {
            try await app.cli.invoke(app.executable, args: ["review"] + selection.sorted() + ["--out", url.path])
            saved = url.path
        }
    }
}
