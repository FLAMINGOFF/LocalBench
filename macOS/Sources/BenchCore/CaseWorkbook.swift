import Foundation

public extension LabDraft {
    /// A private transcript must never inherit prior judges, output previews or model discovery.
    func workloadReplay(_ path: String) -> LabDraft {
        var draft = LabDraft()
        draft.choose(backend)
        draft.endpoint = endpoint
        draft.models = orderedModels
        draft.suites = [.custom]
        draft.dataset = path
        draft.repeats = 1
        return draft
    }
}

public struct ConversationTurn: Identifiable {
    public let id = UUID()
    public var user: String
    public var assistant: String

    public init(user: String = "", assistant: String = "") {
        self.user = user
        self.assistant = assistant
    }
}

public struct CaseDraft: Identifiable {
    public let id = UUID()
    public var key = ""
    public var sourceType = ""
    public var history = [ConversationTurn]()
    private var importedAlternatives: [String]?
    public var prompt = ""
    public var reference = ""
    public var rubric = "exact"
    public var tolerance = "0"
    public var language = ""
    public var difficulty = ""
    public var pair = ""
    public var family = ""
    public var assets = [URL]()
    public var frames = 4
    public var page = 1
    public var sequence = false

    public init() {}

    public static let sourceTypes = ["authored", "generated", "user_reviewed", "imported"]
    public static let rubrics = ["exact", "unscored", "contains", "any_of", "number", "json", "local_judge", "transcript"]
    public static let formats = ["jpg", "jpeg", "png", "wav", "pdf", "mp4", "mov"]
    public var fileType: String { assets.first?.pathExtension.lowercased() ?? "" }
    public var requiresConversion: Bool { ["pdf", "mp4", "mov"].contains(fileType) }

    public func conversion(_ output: URL) -> [String]? {
        guard requiresConversion, let source = assets.first else { return nil }
        return ["media", source.path, "--out", output.path, "--prompt", prompt, "--expected", rubric == "unscored" ? "unscored" : reference,
                "--page", String(page), "--frames", String(frames)]
    }

    public func record(_ number: Int, attachments: [String]) throws -> Data {
        let prefix = " #\(number)"
        let invalid = CLIError(tr("请检查题目、参考答案和评分方式。", "Check the prompt, reference and rubric.") + prefix)
        guard !prompt.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              rubric == "unscored" || !reference.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              sourceType.isEmpty || Self.sourceTypes.contains(sourceType),
              history.count <= 8,
              Self.rubrics.contains(rubric) else { throw invalid }
        var value: [String: Any] = ["id": key.isEmpty ? "case-\(number)" : key, "prompt": prompt, "rubric": rubric]
        for (field, text) in [("language", language), ("difficulty", difficulty), ("family", family), ("pair", pair)]
            where !text.isEmpty { value[field] = text }
        if !sourceType.isEmpty { value["source_type"] = sourceType }
        if !history.isEmpty {
            var messages: [[String: String]] = []
            for turn in history {
                guard !turn.user.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                      !turn.assistant.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { throw invalid }
                messages.append(["role": "user", "content": turn.user])
                messages.append(["role": "assistant", "content": turn.assistant])
            }
            value["history"] = messages
        }
        switch rubric {
        case "unscored": break
        case "number":
            guard let n = Double(reference), n.isFinite, let error = Double(tolerance),
                  error.isFinite, error >= 0 else { throw invalid }
            value["expected"] = n
            value["tolerance"] = error
        case "contains", "any_of":
            if let importedAlternatives, importedAlternatives.joined(separator: "\n") == reference {
                value["expected"] = importedAlternatives
            } else {
                value["expected"] = reference.components(separatedBy: .newlines).filter { !$0.isEmpty }
            }
        case "json":
            guard let object = try? JSONSerialization.jsonObject(with: Data(reference.utf8), options: [.fragmentsAllowed])
            else { throw invalid }
            value["expected"] = object
        default:
            if rubric == "transcript", fileType != "wav" { throw invalid }
            value["expected"] = reference
        }
        if let first = attachments.first {
            if fileType == "wav" { value["audio"] = first }
            else if sequence || ["mp4", "mov"].contains(fileType) { value["frames"] = attachments }
            else if attachments.count == 1 { value["image"] = first }
            else { value["images"] = attachments }
        }
        return try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys])
    }

    public static func load(_ file: URL) throws -> [CaseDraft] {
        let invalid = CLIError(tr("请使用可编辑的本地 JSONL 题集。", "Select a supported local JSONL dataset."))
        let root = file.deletingLastPathComponent().resolvingSymlinksInPath()
        let info = try file.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey])
        guard file.isFileURL, file.pathExtension.lowercased() == "jsonl", info.isRegularFile == true,
              let size = info.fileSize, size <= 4 * 1024 * 1024 else { throw invalid }
        let text = try String(contentsOf: file, encoding: .utf8)
        let lines = text.split(whereSeparator: { $0.isNewline })
        guard (1...256).contains(lines.count) else { throw invalid }
        return try lines.enumerated().map { index, line in
            let unsupported = CLIError(tr("此行含不支持或无效的字段，无法无损编辑。", "Unsupported or invalid fields prevent a lossless edit.") + " #\(index + 1)")
            guard let obj = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any] else {
                throw unsupported
            }
            return try read(obj, root: root, invalid: unsupported)
        }
    }

    private static func read(_ obj: [String: Any], root: URL, invalid: CLIError) throws -> CaseDraft {
        let textFields = ["id", "prompt", "rubric", "language", "difficulty", "family", "pair", "source_type", "image", "audio"]
        let fields = Set(textFields + ["expected", "answer", "tolerance", "history", "frames", "images"])
        guard Set(obj.keys).isSubset(of: fields), let prompt = obj["prompt"] as? String,
              textFields.allSatisfy({ obj[$0] == nil || obj[$0] is String }),
              obj["expected"] == nil || obj["answer"] == nil else { throw invalid }
        var draft = CaseDraft()
        draft.prompt = prompt
        draft.key = obj["id"] as? String ?? ""
        draft.rubric = obj["rubric"] as? String ?? "exact"
        guard rubrics.contains(draft.rubric), obj["tolerance"] == nil || draft.rubric == "number" else { throw invalid }
        let expected = obj["expected"] ?? obj["answer"]
        if draft.rubric == "unscored" {
            guard expected == nil || expected is NSNull || (expected as? String) == "" else { throw invalid }
        } else if let expected {
            try draft.readReference(expected, invalid: invalid)
        } else { throw invalid }
        if let tolerance = obj["tolerance"] {
            guard let value = tolerance as? NSNumber else { throw invalid }
            draft.tolerance = value.stringValue
        }
        draft.language = obj["language"] as? String ?? ""
        draft.difficulty = obj["difficulty"] as? String ?? ""
        draft.family = obj["family"] as? String ?? ""
        draft.pair = obj["pair"] as? String ?? ""
        if let source = obj["source_type"] as? String {
            guard sourceTypes.contains(source) else { throw invalid }
            draft.sourceType = source
        }
        if let messages = obj["history"] {
            guard let rows = messages as? [[String: String]], (2...16).contains(rows.count),
                  rows.count.isMultiple(of: 2) else { throw invalid }
            for i in stride(from: 0, to: rows.count, by: 2) {
                let first = rows[i], second = rows[i + 1]
                guard first.count == 2, second.count == 2, first["role"] == "user", second["role"] == "assistant",
                      let user = first["content"], let assistant = second["content"],
                      !user.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                      !assistant.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { throw invalid }
                draft.history.append(ConversationTurn(user: user, assistant: assistant))
            }
        }
        let media = ["image", "audio", "images", "frames"].filter { obj[$0] != nil }
        guard media.count <= 1 else { throw invalid }
        if let field = media.first {
            draft.sequence = field == "frames"
            let paths: [String]
            if let single = obj[field] as? String, field == "image" || field == "audio" {
                paths = [single]
            } else if let list = obj[field] as? [String], (1...4).contains(list.count),
                      !draft.sequence || list.count >= 2 {
                paths = list
            } else { throw invalid }
            let allowed = field == "audio" ? ["wav"] : ["png", "jpg", "jpeg"]
            draft.assets = try paths.map { name in
                let item = root.appendingPathComponent(name).standardizedFileURL
                guard !name.hasPrefix("/"), !name.contains(".."), !name.contains(":"),
                      item.resolvingSymlinksInPath().path == item.path, item.path.hasPrefix(root.path + "/"),
                      allowed.contains(item.pathExtension.lowercased()),
                      FileManager.default.fileExists(atPath: item.path) else { throw invalid }
                return item
            }
        }
        return draft
    }

    private mutating func readReference(_ expected: Any, invalid: CLIError) throws {
        switch rubric {
        case "json":
            let bytes = try JSONSerialization.data(withJSONObject: expected, options: [.fragmentsAllowed, .sortedKeys])
            reference = String(decoding: bytes, as: UTF8.self)
        case "contains", "any_of":
            if let values = expected as? [String] { importedAlternatives = values }
            else if let value = expected as? String, rubric == "contains" { importedAlternatives = [value] }
            else { throw invalid }
            reference = importedAlternatives?.joined(separator: "\n") ?? ""
        case "number":
            guard let value = expected as? NSNumber else { throw invalid }
            reference = value.stringValue
        default:
            guard let value = expected as? String else { throw invalid }
            reference = value
        }
    }

}

private struct MediaPackage: Decodable { let dataset: String }

public enum CaseWorkbook {
    /// Assemble a private, self-contained copy. Validate with the same parser used by the Lab.
    @MainActor
    public static func save(_ tasks: [CaseDraft], in folder: URL, cli: CLI, executable: String) async throws -> URL {
        let fm = FileManager.default
        let id = UUID().uuidString
        let temp = folder.appendingPathComponent(".LocalBench-" + id, isDirectory: true)
        let final = folder.appendingPathComponent("LocalBench-" + String(id.prefix(8)), isDirectory: true)
        let invalid = CLIError(tr("请检查附件格式和大小。", "Check attachment formats and sizes."))
        guard (1...256).contains(tasks.count), folder.isFileURL else { throw invalid }
        try fm.createDirectory(at: temp, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        defer { try? fm.removeItem(at: temp) }
        var data = Data()
        var total = 0
        for (index, task) in tasks.enumerated() {
            var paths = [String]()
            let subfolder = "media-\(index + 1)"
            let target = temp.appendingPathComponent(subfolder, isDirectory: true)
            if let args = task.conversion(target) {
                guard task.assets.count == 1 else { throw invalid }
                let result = try await cli.query(MediaPackage.self, at: executable, args: args)
                let file = target.appendingPathComponent("dataset.jsonl")
                guard URL(fileURLWithPath: result.dataset).resolvingSymlinksInPath() == file.resolvingSymlinksInPath()
                else { throw invalid }
                let count = task.fileType == "pdf" ? 1 : task.frames
                paths = (0..<count).map { "\(subfolder)/view-\($0).jpg" }
                try fm.removeItem(at: file)
            } else {
                for (n, asset) in task.assets.enumerated() {
                    let ext = asset.pathExtension.lowercased()
                    let properties = try asset.resourceValues(forKeys: [.isRegularFileKey, .fileSizeKey, .isSymbolicLinkKey])
                    guard asset.isFileURL, ["png", "jpg", "jpeg", "wav"].contains(ext),
                          properties.isRegularFile == true, properties.isSymbolicLink != true,
                          let bytes = properties.fileSize, bytes <= 4 * 1024 * 1024 else { throw invalid }
                    total += bytes
                    guard total <= 16 * 1024 * 1024 else { throw invalid }
                    let name = "asset-\(index + 1)-\(n).\(ext)"
                    try fm.copyItem(at: asset, to: temp.appendingPathComponent(name))
                    paths.append(name)
                }
            }
            data.append(try task.record(index + 1, attachments: paths))
            data.append(10)
            guard data.count <= 4 * 1024 * 1024 else { throw invalid }
        }
        let file = temp.appendingPathComponent("dataset.jsonl")
        try data.write(to: file, options: .atomic)
        let args = ["lab-preview", "--backend", "demo", "--model", "demo:a", "--suite", "custom",
                    "--dataset", file.path, "--format", "jsonl", "--limit", "0"]
        _ = try await cli.query(LabPlan.self, at: executable, args: args)
        try fm.moveItem(at: temp, to: final)
        return final.appendingPathComponent("dataset.jsonl")
    }
}
