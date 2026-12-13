import Foundation

public struct CLIError: LocalizedError {
    public let errorDescription: String?
    public init(_ message: String) { errorDescription = message }
}

private struct Failure: Decodable {
    let error: String?
    let reason: String?
}

/// A single active child, with no shell interpolation or access to the evidence store.
@MainActor
public final class CLI {
    private var child: Process?

    public init() {}

    public static var defaultPath: String {
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let standard = ["\(home)/.local/bin", "/opt/homebrew/bin", "/usr/local/bin"]
        let search = (ProcessInfo.processInfo.environment["PATH"] ?? "").components(separatedBy: ":")
        return (search + standard).filter { $0.hasPrefix("/") }
            .map { "\($0)/localbench" }
            .first { FileManager.default.isExecutableFile(atPath: $0) }
            ?? "\(home)/.local/bin/localbench"
    }

    public func signal(stop: Bool) {
        guard let child, child.isRunning else { return }
        if stop { child.terminate() } else { child.interrupt() }
    }

    public func query<T: Decodable>(_ type: T.Type, at path: String, args: [String]) async throws -> T {
        let data = try await invoke(path, args: args)
        return try decode(type, from: data)
    }

    @discardableResult
    public func invoke(
        _ path: String, args: [String], onEvent: ((Event) -> Void)? = nil
    ) async throws -> Data {
        guard child == nil else { throw CLIError("已有命令在执行。") }
        guard path.hasPrefix("/"), FileManager.default.isExecutableFile(atPath: path) else {
            throw CLIError("找不到 localbench。请在侧栏选择已安装的命令行程序。")
        }
        let process = Process()
        child = process
        defer { child = nil }
        let output = Pipe()
        let errors = Pipe()
        process.executableURL = URL(fileURLWithPath: path)
        process.arguments = args + ["--json"]
        // Finder launches with a much smaller PATH than a login shell.
        var environment = ProcessInfo.processInfo.environment
        let inherited = environment["PATH"] ?? "/usr/bin:/bin"
        environment["PATH"] = inherited + ":/opt/homebrew/bin:/usr/local/bin"
        process.environment = environment
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = output
        process.standardError = errors
        try process.run()
        // Drain both pipes independently. Diagnostics must never block delivery of progress events.
        let stderr = Task.detached { errors.fileHandleForReading.readDataToEndOfFile() }
        var data = Data()
        var invalidLine = false
        var failure: String?
        var receivedStatus = false
        if let onEvent {
            do {
                for try await line in output.fileHandleForReading.bytes.lines where !line.isEmpty {
                    let bytes = Data(line.utf8)
                    if let message = try? decode(Failure.self, from: bytes).error {
                        failure = message
                    } else if let event = try? decode(Event.self, from: bytes) {
                        if event.event == "session_end" || event.event == "configuration_changed" {
                            receivedStatus = event.status != nil
                        }
                        onEvent(event)
                    } else {
                        invalidLine = true
                    }
                }
            } catch {
                signal(stop: false)
                invalidLine = true
            }
        } else {
            data = await Task.detached { output.fileHandleForReading.readDataToEndOfFile() }.value
        }
        let diagnostics = await stderr.value
        await Task.detached { process.waitUntilExit() }.value
        let reportedStop = process.terminationStatus == 2 && receivedStatus && diagnostics.isEmpty
        guard process.terminationStatus == 0 || reportedStop, !invalidLine, failure == nil else {
            let info = try? decode(Failure.self, from: diagnostics.isEmpty ? data : diagnostics)
            let fallback = String(decoding: diagnostics.prefix(1024), as: UTF8.self)
            let message = failure ?? info?.error ?? info?.reason ?? fallback
            throw CLIError(message.isEmpty ? "命令中断或输出格式不兼容。请检查运行历史。" : message)
        }
        return data
    }
}
