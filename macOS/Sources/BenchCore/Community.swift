import Foundation

public enum CommunityRequest {
    case local, sync, load(URL)

    public var arguments: [String] {
        let args = ["community", "list"]
        switch self {
        case .local: return args
        case .sync: return args + ["--sync"]
        case .load(let url): return args + ["--import", url.path]
        }
    }
}

public extension LabReport {
    /// Preserve original report indices. The CLI independently validates the selected row.
    var communityRows: [Int] {
        guard status == "complete", !synthetic, settings?.kvTypes?.isEmpty != false, settings?.speculative != true else { return [] }
        return rows.indices.filter { index in
            let row = rows[index]
            return row.suite == "performance" && row.status == "complete"
                && row.count > 0 && row.errors == 0 && row.count == (settings?.repeat ?? row.count)
                && (row.variant?.kvType ?? "").isEmpty && (row.variant?.draft ?? "").isEmpty
                && ["ttft_s", "generation_tps", "total_s"].allSatisfy {
                    guard let stat = row.metrics[$0], let value = stat.mean else { return false }
                    return stat.n == row.count && value.isFinite && value > 0
                }
        }
    }

    func communityExport(row: Int, to url: URL, signingKey: URL? = nil) -> [String]? {
        guard communityRows.contains(row), url.isFileURL else { return nil }
        var arguments = ["community", "export", run, "--row", String(row), "--out", url.path]
        if let key = signingKey {
            guard key.isFileURL, key.standardizedFileURL != url.standardizedFileURL else { return nil }
            arguments += ["--sign-key", key.path]
        }
        return arguments
    }
}

public struct CommunityEntry: Decodable, Identifiable, Equatable {
    public let v: Int
    public let id, version, model, backend, chip, cohort, suite, status: String
    public let synthetic: Bool
    public let seed: Int
    public let memoryGib, context, inputTokens, outputTokens, warmup, concurrency: Int
    public let `repeat`: Int
    public let ttftS, generationTps, totalS: Double
    public let throughputTps: Double?
    public let sampleCount: Int?
    public let actualInputTokens, actualOutputTokens: Double?
    public let generationSource, quantization, workloadDigest, lengthDigest: String?
    public let rank, issue: Int?
    public struct Signature: Decodable, Equatable {
        public let key, sig: String
    }
    public let signature: Signature?
    public let source, published, review, modelDigest, engineDigest, evidenceDigest, powerSource: String?
    public let joulesPerToken: Double?
    public let flags: [String]?

    public var reviewLabel: String {
        switch review {
        case "trusted": return tr("已信任签名者", "Trusted signer")
        case "signed": return tr("签名有效，未信任", "Signed, untrusted key")
        case "legacy": return tr("旧版，仅展示", "Legacy, display only")
        case "flagged": return tr("异常待复核", "Flagged for review")
        case "unavailable": return tr("无法验证签名", "Verification unavailable")
        default: return tr("未签名自报", "Unsigned self-report")
        }
    }

    public var cohortLabel: String {
        let format = tr("%ld 上下文 · %ld 入 / %ld 出 · %ld 并发 · %ld 预热 · %ld 次 · 种子 %ld · v%@",
                        "%ld context · %ld in / %ld out · %ld concurrent · %ld warmups · %ld repeats · seed %ld · v%@")
        return String(format: format, context, inputTokens, outputTokens, concurrency, warmup, self.repeat, seed, version)
    }

    public var observed: String? {
        guard let generationSource else { return nil }
        let input = actualInputTokens.map { String(format: "%.1f", $0) } ?? "?"
        let output = actualOutputTokens.map { String(format: "%.1f", $0) } ?? "?"
        return "\(generationSource) · \(input) → \(output) tokens"
    }

    public var issueURL: URL? {
        guard source == "github", let issue, issue > 0 else { return nil }
        return URL(string: "https://github.com/FLAMINGOFF/LocalBench/issues/\(issue)")
    }
}

public struct CommunityBoard: Decodable {
    public let entries: [CommunityEntry]
    public let imported, rejected: Int
    public let synced: Bool
    public let caveat: String

    /// Ranks come from the CLI and remain within the original cohort after filtering.
    public var cohorts: [CommunityEntry] {
        var seen: Set<String> = []
        return entries.filter { seen.insert($0.cohort).inserted }
    }

    public func results(cohort: String, search: String) -> [CommunityEntry] {
        let term = search.trimmingCharacters(in: .whitespacesAndNewlines)
        return entries.filter { entry in
            entry.cohort == cohort && (term.isEmpty || [entry.model, entry.chip, entry.backend]
                .contains { $0.localizedCaseInsensitiveContains(term) })
        }.sorted { ($0.rank ?? Int.max, $0.id) < ($1.rank ?? Int.max, $1.id) }
    }
}

public struct CommunityExport: Decodable, Identifiable {
    public let entry: CommunityEntry
    public let path, url: String
    public var id: String { entry.id }

    public struct Draft {
        public let title, body: String
        public let destination: URL
    }

    /// Validate both the destination and the payload before allowing a browser handoff.
    /// Python's urlencode uses '+' for spaces, while URLComponents treats it literally.
    public var draft: Draft? {
        let base = "https://github.com/FLAMINGOFF/LocalBench/issues/new"
        guard url.hasPrefix(base + "?"),
              let parts = URLComponents(string: url.replacingOccurrences(of: "+", with: "%20")),
              parts.fragment == nil, let items = parts.queryItems, items.count == 2,
              let title = items.first(where: { $0.name == "title" })?.value,
              title == "[LocalBench benchmark v\(entry.v)] \(entry.id.prefix(12))",
              let body = items.first(where: { $0.name == "body" })?.value,
              var destination = URLComponents(string: base)
        else { return nil }

        let start = "<!-- localbench-v\(entry.v) -->\n```json\n"
        let end = "\n```"
        guard body.hasPrefix(start), body.hasSuffix(end), [1, 2, 3].contains(entry.v),
              entry.suite == "performance", entry.status == "complete", !entry.synthetic
        else { return nil }
        let json = Data(body.dropFirst(start.count).dropLast(end.count).utf8)
        var fields: Set<String> = [
            "v", "id", "version", "model", "backend", "chip", "cohort", "memory_gib",
            "context", "input_tokens", "output_tokens", "warmup", "concurrency", "repeat",
            "ttft_s", "generation_tps", "total_s", "throughput_tps", "seed", "suite", "status", "synthetic"
        ]
        if entry.v >= 2 {
            fields.formUnion(["sample_count", "actual_input_tokens", "actual_output_tokens",
                              "generation_source", "quantization", "workload_digest", "length_digest"])
        }
        if entry.v == 3 {
            fields.formUnion(["model_digest", "engine_digest", "evidence_digest", "power_source",
                              "joules_per_token", "signature"])
        }
        guard let object = try? JSONSerialization.jsonObject(with: json) as? [String: Any],
              Set(object.keys) == fields,
              let submitted = try? decode(CommunityEntry.self, from: json), submitted == entry
        else { return nil }

        if let proof = object["signature"] as? [String: Any] {
            guard Set(proof.keys) == Set(["key", "sig"]), let signature = entry.signature,
                  Data(base64Encoded: signature.key)?.count == 32,
                  Data(base64Encoded: signature.sig)?.count == 64 else { return nil }
        }
        destination.queryItems = [URLQueryItem(name: "title", value: title), URLQueryItem(name: "body", value: body)]
        destination.percentEncodedQuery = destination.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
        guard let checked = destination.url else { return nil }
        return Draft(title: title, body: body, destination: checked)
    }
}
