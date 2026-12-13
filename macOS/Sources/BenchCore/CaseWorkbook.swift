import Foundation

public struct CaseDraft: Identifiable {
    public let id = UUID()
    public var key = ""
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

    public static let rubrics = ["exact", "contains", "any_of", "number", "json", "local_judge", "transcript"]
    public static let formats = ["jpg", "jpeg", "png", "wav", "pdf", "mp4", "mov"]
    public var fileType: String { assets.first?.pathExtension.lowercased() ?? "" }
    public var requiresConversion: Bool { ["pdf", "mp4", "mov"].contains(fileType) }

    public func conversion(_ output: URL) -> [String]? {
        guard requiresConversion, let source = assets.first else { return nil }
        return ["media", source.path, "--out", output.path, "--prompt", prompt, "--expected", reference,
                "--page", String(page), "--frames", String(frames)]
    }

    public func record(_ number: Int, attachments: [String]) throws -> Data {
        let prefix = " #\(number)"
        let invalid = CLIError(tr("请检查题目、参考答案和评分方式。", "Check the prompt, reference and rubric.") + prefix)
        guard !prompt.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              !reference.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              Self.rubrics.contains(rubric) else { throw invalid }
        var value: [String: Any] = ["id": key.isEmpty ? "case-\(number)" : key, "prompt": prompt, "rubric": rubric]
        for (field, text) in [("language", language), ("difficulty", difficulty), ("family", family), ("pair", pair)]
            where !text.isEmpty { value[field] = text }
        switch rubric {
        case "number":
            guard let n = Double(reference), n.isFinite, let error = Double(tolerance),
                  error.isFinite, error >= 0 else { throw invalid }
            value["expected"] = n
            value["tolerance"] = error
        case "contains", "any_of":
            value["expected"] = reference.components(separatedBy: .newlines).filter { !$0.isEmpty }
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
        let manager = FileManager.default
        let root = file.deletingLastPathComponent().resolvingSymlinksInPath()
        let info = try file.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey])
        guard file.isFileURL, file.pathExtension.lowercased() == "jsonl", info.isRegularFile == true,
              let size = info.fileSize, size <= 4 * 1024 * 1024 else { throw invalid }
        let text = try String(contentsOf: file, encoding: .utf8)
        let lines = text.split(whereSeparator: { $0.isNewline })
        guard (1...256).contains(lines.count) else { throw invalid }
        return try lines.map { line in
            guard let obj = try JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any],
                  let prompt = obj["prompt"] as? String, let expected = obj["expected"] ?? obj["answer"]
            else { throw invalid }
            var draft = CaseDraft()
            draft.prompt = prompt
            draft.key = obj["id"] as? String ?? ""
            draft.rubric = obj["rubric"] as? String ?? "exact"
            guard rubrics.contains(draft.rubric) else { throw invalid }
            if draft.rubric == "json" {
                let bytes = try JSONSerialization.data(withJSONObject: expected, options: [.fragmentsAllowed, .sortedKeys])
                draft.reference = String(decoding: bytes, as: UTF8.self)
            } else if let values = expected as? [String] {
                draft.reference = values.joined(separator: "\n")
            } else if let value = expected as? String { draft.reference = value }
            else if let n = expected as? NSNumber { draft.reference = n.stringValue }
            else { throw invalid }
            draft.tolerance = (obj["tolerance"] as? NSNumber)?.stringValue ?? "0"
            draft.language = obj["language"] as? String ?? ""
            draft.difficulty = obj["difficulty"] as? String ?? ""
            draft.family = obj["family"] as? String ?? ""
            draft.pair = obj["pair"] as? String ?? ""
            draft.sequence = obj["frames"] != nil
            let single = obj["image"] as? String ?? obj["audio"] as? String
            let list = obj["images"] as? [String] ?? obj["frames"] as? [String] ?? []
            let attachments = single.map { [$0] } ?? list
            draft.assets = try attachments.map { name in
                let item = root.appendingPathComponent(name).standardizedFileURL
                guard !name.hasPrefix("/"), !name.contains(".."), !name.contains(":"),
                      item.resolvingSymlinksInPath().path == item.path, item.path.hasPrefix(root.path + "/"),
                      ["png", "jpg", "jpeg", "wav"].contains(item.pathExtension.lowercased()),
                      manager.fileExists(atPath: item.path) else { throw invalid }
                return item
            }
            return draft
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

