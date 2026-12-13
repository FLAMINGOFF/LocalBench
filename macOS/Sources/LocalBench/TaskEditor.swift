import AppKit
import BenchCore
import SwiftUI
import UniformTypeIdentifiers

@MainActor
struct TaskEditor: View {
    @EnvironmentObject private var app: Workspace
    @State private var items = [CaseDraft()]
    @State private var position = 0
    @State private var error: String?
    @State private var replace = false

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Label(tr("题集编辑器", "Dataset editor"), systemImage: "square.and.pencil").font(.title2.bold())
                Spacer()
                Button(tr("打开 JSONL", "Open JSONL")) { replace = true }
                Button(tr("添加题目", "Add task")) {
                    items.append(CaseDraft())
                    position = items.count - 1
                }.disabled(items.count >= 256).keyboardShortcut("n", modifiers: [.command, .shift])
            }
            HStack(alignment: .top, spacing: 14) {
                sidebar
                Divider()
                if items.indices.contains(position) {
                    let item = items[position]
                    TaskForm(task: binding(item)).id(item.id)
                }
            }
            if let message = error {
                Text(message).lineLimit(3).foregroundStyle(.orange).textSelection(.enabled)
            }
            if app.busy { ProgressView().progressViewStyle(.linear) }
            HStack {
                Text(tr("保存为独立文件夹，原文件保持不变。", "Saves a new folder and leaves originals unchanged."))
                    .font(.callout).foregroundStyle(.secondary)
                Spacer()
                Button(tr("取消", "Cancel")) { app.taskEditor = false }.keyboardShortcut(.cancelAction)
                Button(tr("保存并使用", "Save and use")) { save() }
                    .buttonStyle(.borderedProminent).keyboardShortcut(.return, modifiers: .command)
            }
        }
        .padding(20).frame(width: 820, height: 590).disabled(app.busy)
        .interactiveDismissDisabled(app.busy)
        .confirmationDialog(tr("打开文件会替换当前草稿。", "Opening a file replaces the current draft."),
                            isPresented: $replace, titleVisibility: .visible) {
            Button(tr("打开 JSONL", "Open JSONL")) { read() }
            Button(tr("取消", "Cancel"), role: .cancel) {}
        }
    }

    private func binding(_ initial: CaseDraft) -> Binding<CaseDraft> {
        Binding(get: { items.first { $0.id == initial.id } ?? initial }, set: { value in
            if let i = items.firstIndex(where: { $0.id == value.id }) { items[i] = value }
        })
    }

    private var sidebar: some View {
        VStack {
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 4) {
                    ForEach(items.indices, id: \.self) { i in
                        Button { position = i } label: {
                            HStack {
                                Text(String(i + 1)).foregroundStyle(.secondary)
                                Text(items[i].prompt.isEmpty ? tr("未填写", "Untitled") : items[i].prompt)
                                    .lineLimit(2).frame(maxWidth: .infinity, alignment: .leading)
                            }.padding(8).contentShape(Rectangle())
                                .background(position == i ? Color.teal.opacity(0.14) : .clear,
                                            in: RoundedRectangle(cornerRadius: 8))
                        }.buttonStyle(.plain)
                    }
                }
            }
            HStack {
                Button { move(-1) } label: {
                    Label(tr("上移", "Move up"), systemImage: "chevron.up")
                }.disabled(position == 0)
                Button { move(1) } label: {
                    Label(tr("下移", "Move down"), systemImage: "chevron.down")
                }.disabled(position + 1 >= items.count)
                Spacer()
                Button(role: .destructive) {
                    items.remove(at: position)
                    position = min(position, items.count - 1)
                } label: {
                    Label(tr("移除", "Remove"), systemImage: "trash")
                }.disabled(items.count == 1)
            }.labelStyle(.iconOnly)
        }.frame(width: 170)
    }

    private func move(_ offset: Int) {
        items.swapAt(position, position + offset)
        position += offset
    }

    private func read() {
        let panel = NSOpenPanel()
        if let type = UTType(filenameExtension: "jsonl") { panel.allowedContentTypes = [type] }
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            items = try CaseDraft.load(url)
            position = 0
            error = nil
        } catch { self.error = error.localizedDescription }
    }

    private func save() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true
        guard panel.runModal() == .OK, let folder = panel.url else { return }
        let snapshot = items
        error = nil
        app.perform {
            do {
                let file = try await CaseWorkbook.save(snapshot, in: folder, cli: app.cli, executable: app.executable)
                app.labDraft.dataset = file.path
                app.labDraft.experiments.format = "jsonl"
                app.labDraft.suites.insert(.custom)
                app.taskEditor = false
            } catch { self.error = error.localizedDescription }
        }
    }
}

@MainActor
private struct TaskForm: View {
    @Binding var task: CaseDraft
    @State private var targeted = false
    @State private var invalid = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    TextField(tr("题号（可选）", "Task ID (optional)"), text: $task.key)
                    Picker(tr("评分方式", "Rubric"), selection: $task.rubric) {
                        ForEach(CaseDraft.rubrics, id: \.self) { value in Text(value).tag(value) }
                    }
                }
                conversation
                edit(tr("问题", "Prompt"), text: $task.prompt)
                if task.rubric == "unscored" {
                    Text(quickText("只测性能，不保存参考答案。", "Performance only. No reference is saved.",
                                   "性能のみ測定し、参照解答は保存しません。", "성능만 측정하며 참조 답안은 저장하지 않습니다."))
                        .font(.caption).foregroundStyle(.secondary)
                } else {
                    edit(tr("参考答案", "Reference answer"), text: $task.reference)
                }
                if task.rubric == "number" {
                    TextField(tr("数值容差", "Numeric tolerance"), text: $task.tolerance)
                } else if ["contains", "any_of"].contains(task.rubric) {
                    Text(tr("每项单独一行。", "Enter one value per line.")).font(.caption)
                }
                tags
                media
            }.padding(.trailing, 8).textFieldStyle(.roundedBorder)
        }
    }

    private func edit(_ title: String, text: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.headline)
            TextEditor(text: text).font(.body).frame(height: 68).padding(5)
                .background(Color(nsColor: .textBackgroundColor), in: RoundedRectangle(cornerRadius: 7))
                .overlay(RoundedRectangle(cornerRadius: 7).stroke(Color.secondary.opacity(0.3)))
                .accessibilityLabel(title)
        }
    }

    private var conversation: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(quickText("前序对话", "Conversation history", "会話履歴", "대화 기록")).font(.headline)
                Text("\(task.history.count) / 8").foregroundStyle(.secondary)
                Spacer()
                Button(quickText("添加一轮", "Add turn", "会話を追加", "대화 추가")) {
                    task.history.append(ConversationTurn())
                }.disabled(task.history.count >= 8)
            }
            if !task.history.isEmpty {
                Text(quickText("评测时会向所选服务发送以下历史消息。", "These prior messages are sent to the selected service.",
                               "以下の履歴は選択したサービスに送信されます。", "이전 메시지는 선택한 서비스로 전송됩니다."))
                    .foregroundStyle(.secondary).font(.caption)
            }
            ForEach($task.history) { $turn in
                VStack(alignment: .leading, spacing: 6) {
                    edit(quickText("用户", "User", "ユーザー", "사용자"), text: $turn.user)
                    edit(quickText("助手", "Assistant", "アシスタント", "어시스턴트"), text: $turn.assistant)
                    Button(tr("移除", "Remove"), role: .destructive) {
                        let id = turn.id
                        task.history.removeAll { $0.id == id }
                    }
                }.padding(10).background(Color.teal.opacity(0.06), in: RoundedRectangle(cornerRadius: 8))
            }
        }
    }

    private var tags: some View {
        VStack {
            HStack {
                Picker(tr("语言", "Language"), selection: $task.language) {
                    Text("—").tag("")
                    Text("中文").tag("zh")
                    Text("English").tag("en")
                }
                Picker(tr("难度", "Difficulty"), selection: $task.difficulty) {
                    Text("—").tag("")
                    Text(tr("简单", "Easy")).tag("easy")
                    Text(tr("中等", "Medium")).tag("medium")
                    Text(tr("困难", "Hard")).tag("hard")
                }
            }
            Picker(quickText("题目来源", "Source type", "問題の出典", "문제 출처"), selection: $task.sourceType) {
                Text("—").tag("")
                ForEach(CaseDraft.sourceTypes, id: \.self) { source in Text(source).tag(source) }
            }
            HStack {
                TextField(tr("分组（可选）", "Family (optional)"), text: $task.family)
                TextField(tr("配对编号（可选）", "Pair ID (optional)"), text: $task.pair)
            }
        }
    }

    @ViewBuilder private var media: some View {
        HStack {
            Text(tr("拖入图片、WAV、PDF 或视频", "Drop images, WAV, PDF or video"))
            Spacer()
            Button(tr("选择附件", "Choose media")) {
                let picker = NSOpenPanel()
                picker.allowsMultipleSelection = true
                picker.allowedContentTypes = CaseDraft.formats.compactMap { UTType(filenameExtension: $0) }
                if picker.runModal() == .OK { _ = attach(picker.urls) }
            }
        }.padding(12).background(Color.teal.opacity(targeted ? 0.2 : 0.06), in: RoundedRectangle(cornerRadius: 8))
            .dropDestination(for: URL.self) { urls, _ in attach(urls) } isTargeted: { targeted = $0 }
        if invalid {
            Text(tr("请选择一份媒体文件或最多四张图片。", "Choose one media file or up to four images."))
                .foregroundStyle(.orange)
        }
        if !task.assets.isEmpty {
            HStack {
                Text(task.assets.map(\.lastPathComponent).joined(separator: " · ")).lineLimit(2)
                Spacer()
                Button(tr("移除", "Remove")) { task.assets = []; task.sequence = false }
            }
            if task.fileType == "pdf" {
                Stepper(tr("页码", "Page") + " \(task.page)", value: $task.page, in: 1...10000)
            } else if task.requiresConversion {
                Stepper(tr("抽帧数", "Frames") + " \(task.frames)", value: $task.frames, in: 2...4)
            } else if task.assets.count > 1 {
                Toggle(tr("按视频帧顺序提交", "Submit as ordered video frames"), isOn: $task.sequence)
            }
        }
    }

    private func attach(_ urls: [URL]) -> Bool {
        let allowed = urls.count == 1 ? CaseDraft.formats : ["jpg", "jpeg", "png"]
        let valid = (1...4).contains(urls.count)
            && urls.allSatisfy { $0.isFileURL && allowed.contains($0.pathExtension.lowercased()) }
        invalid = !valid
        if valid { task.assets = urls; task.sequence = false }
        return valid
    }
}
