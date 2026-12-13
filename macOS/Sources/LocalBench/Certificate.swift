import AppKit
import BenchCore
import CoreImage
import SwiftUI
import UniformTypeIdentifiers

private var certificateTitle: String {
    quickText("硬件实测凭证", "Hardware certificate", "ハードウェア測定証明書", "하드웨어 측정 인증서")
}

private var verifyTitle: String {
    quickText("核验 JSON", "Verify JSON", "JSON を検証", "JSON 검증")
}

extension Workspace {
    func verifyCertificateLink(_ url: URL) {
        guard let id = LocalCertificate.identifier(in: url) else { return }
        if busy { pendingVerification = id } else { verifyCertificate(id: id) }
    }

    func verifyCertificate(id: String) {
        guard let url = URL(string: "localbench://certificate/" + id),
              LocalCertificate.identifier(in: url) == id else { return }
        requestCertificate(["certificate-verify", "--id", id])
    }

    func verifyCertificateFile() {
        let picker = NSOpenPanel()
        picker.allowedContentTypes = [.json]
        picker.allowsMultipleSelection = false
        guard picker.runModal() == .OK, let url = picker.url, url.isFileURL,
              url.pathExtension.lowercased() == "json" else { return }
        requestCertificate(["certificate-verify", url.path])
    }

    func requestCertificate(_ args: [String]) {
        perform { [self] in
            certificate = nil
            certificate = try await cli.query(LocalCertificate.self, at: executable, args: args)
            showCertificate = true
        }
    }
}

@MainActor
struct CertificateActions: View {
    @EnvironmentObject private var app: Workspace
    let report: CheckupReport
    var body: some View {
        Panel(certificateTitle, icon: "checkmark.seal") {
            HStack {
                Button(quickText("创建凭证", "Create certificate", "証明書を作成", "인증서 만들기")) {
                    app.requestCertificate(["certificate", report.run])
                }.disabled(report.hardware?.overall == nil || report.status != "completed")
                Button(verifyTitle) { app.verifyCertificateFile() }
            }.disabled(app.busy)
            Text(quickText("须完成标准或专业模式的六项硬件测试，并有连续功耗数据。凭证保存在本机。",
                           "Requires six hardware scores and continuous power data in Standard or Pro. Certificates stay on this Mac.",
                           "標準またはプロの全 6 項目と連続した電力測定が必要です。ローカルに保存します。",
                           "표준 또는 전문가 모드에서 6개 항목과 연속 전력 데이터가 필요합니다. 인증서는 로컬에 저장됩니다."))
                .font(.caption).foregroundStyle(.secondary)
        }
    }
}

@MainActor
struct CertificateSheet: View {
    @EnvironmentObject private var app: Workspace
    @Environment(\.dismiss) private var dismiss
    @State private var error: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Label(certificateTitle, systemImage: "checkmark.seal").font(.title2.bold())
                Spacer()
                Button(verifyTitle) { app.verifyCertificateFile() }.disabled(app.busy)
                Button(tr("完成", "Done")) { dismiss() }.keyboardShortcut(.cancelAction)
            }
            if let data = app.certificate {
                if data.canShare {
                    CertificateCard(data: data)
                    exports(data)
                } else {
                    Label(quickText("无法核验证据。请检查凭证文件或本机档案。", "Could not verify the evidence. Check the file or local archive.",
                                    "ファイルまたはローカルの記録を確認してください。", "파일 또는 로컬 기록을 확인하세요."),
                          systemImage: "exclamationmark.triangle").foregroundStyle(.orange)
                    Text(data.issues.map(checkLabel).joined(separator: " · ")).font(.caption).textSelection(.enabled)
                }
            }
            if app.busy { ProgressView().progressViewStyle(.linear) }
            if let message = error ?? app.notice { Text(message).foregroundStyle(.orange).lineLimit(3) }
            Text(quickText("核验会检查文件摘要并复算分数。外部文件无法证明设备归属。二维码仅包含线上核验页与摘要。导出前请检查芯片、内存、日期等信息。",
                           "Verification checks the digest and recomputes scores. External files cannot establish device ownership. The QR links to the web verifier with the digest. Review chip, memory and date before sharing.",
                           "ハッシュと得点を再計算します。外部ファイルから所有者は確認できません。QR は検証サイトとハッシュのみを含みます。公開前に機種や日時を確認してください。",
                           "해시와 점수를 다시 계산합니다. 외부 파일은 기기 소유권을 증명하지 않습니다. QR은 검증 페이지와 해시만 포함합니다. 공유 전 기기 정보와 날짜를 확인하세요."))
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }.padding(20).frame(width: 746)
    }

    private func exports(_ data: LocalCertificate) -> some View {
        HStack {
            Button("PNG") { save(data, type: .png) }
            Button("PDF") { save(data, type: .pdf) }
            if data.source == "local" || data.source == "verified_local" {
                Button("HTML + JSON") {
                    let picker = NSOpenPanel()
                    picker.canChooseDirectories = true
                    picker.canChooseFiles = false
                    picker.canCreateDirectories = true
                    guard picker.runModal() == .OK, let folder = picker.url, folder.isFileURL else { return }
                    let path = folder.appendingPathComponent("LocalBench-" + String(UUID().uuidString.prefix(8)))
                    app.requestCertificate(["certificate", data.run, "--out", path.path])
                }
            }
            if let file = data.localJSON {
                Button(quickText("在访达中显示", "Show in Finder", "Finder で表示", "Finder에서 보기")) {
                    NSWorkspace.shared.activateFileViewerSelecting([file])
                }
            }
            Spacer()
            Button(quickText("复制摘要", "Copy digest", "ハッシュをコピー", "해시 복사")) {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(data.id, forType: .string)
            }
        }.disabled(app.busy)
    }

    private func save(_ data: LocalCertificate, type: UTType) {
        let picker = NSSavePanel()
        picker.allowedContentTypes = [type]
        picker.nameFieldStringValue = "LocalBench-" + String(data.id.prefix(12)) + (type == .pdf ? ".pdf" : ".png")
        guard picker.runModal() == .OK, let url = picker.url, url.isFileURL else { return }
        do {
            error = nil
            let card = CertificateCard(data: data)
            let bytes = type == .pdf ? try card.pdf() : try labPNG(card)
            try bytes.write(to: url, options: .atomic)
        } catch { self.error = error.localizedDescription }
    }
}

@MainActor
struct CertificateCard: View {
    let data: LocalCertificate
    static let size = CGSize(width: 706, height: 394)

    private var origin: String {
        if data.source == "user_submitted" {
            return quickText("外部文件 · 内容一致", "External file · consistent", "外部ファイル・整合", "외부 파일 · 일치")
        }
        return quickText("与本机记录一致", "Matches local evidence", "ローカル記録と一致", "로컬 기록과 일치")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            HStack {
                Label("LOCALBENCH", systemImage: "cpu").font(.headline.monospaced())
                Text(" / " + certificateTitle).foregroundStyle(.secondary)
                Spacer()
                Label(origin, systemImage: "checkmark.seal").font(.caption.weight(.medium)).foregroundStyle(.mint)
            }
            Divider().overlay(.white.opacity(0.18))
            HStack(spacing: 24) {
                VStack(alignment: .leading, spacing: 7) {
                    Text(data.chip).font(.system(size: 30, weight: .bold, design: .rounded))
                    Text(memory(data.physical) + " · " + checkLabel(data.mode ?? "standard")).font(.headline)
                    Text(labDate(data.created)).font(.callout.monospacedDigit()).foregroundStyle(.secondary)
                }
                Spacer()
                Text(data.grade ?? "—").font(.system(size: 56, weight: .heavy, design: .rounded)).foregroundStyle(.mint)
                ScoreRing(score: data.score).frame(width: 105, height: 105)
            }
            HStack {
                ForEach(data.scores ?? []) { score in
                    VStack(spacing: 5) {
                        Text(score.axis == "memory" ? tr("内存", "Memory") : checkLabel(score.axis))
                            .font(.caption).foregroundStyle(.secondary).lineLimit(1).minimumScaleFactor(0.7)
                        Text(score.value.map { String(format: "%.1f", $0) } ?? "—")
                            .font(.headline.monospacedDigit())
                    }.frame(maxWidth: .infinity)
                }
            }.padding(.vertical, 11).background(.white.opacity(0.09), in: RoundedRectangle(cornerRadius: 10))
            Spacer(minLength: 0)
            HStack(spacing: 18) {
                VStack(alignment: .leading, spacing: 7) {
                    let rank = data.percentile.map { String(format: "%.1f%%", $0) } ?? "—"
                    Text(quickText("本机历史百分位", "Local history percentile", "ローカル履歴の百分位", "로컬 기록 백분위") +
                         "  " + rank + "   ·   n = \(data.sampleCount)").font(.caption)
                    Text("SHA-256").font(.caption.bold()).foregroundStyle(.mint)
                    Text(data.id).font(.system(size: 11, design: .monospaced)).textSelection(.enabled)
                }
                Spacer()
                if let image = Self.qr(data) {
                    Image(decorative: image, scale: 1).interpolation(.none).resizable().frame(width: 90, height: 90)
                        .padding(7).background(.white, in: RoundedRectangle(cornerRadius: 6))
                        .accessibilityLabel(verifyTitle)
                }
            }
        }.padding(24).frame(width: Self.size.width, height: Self.size.height)
            .foregroundStyle(.white)
            .background(LinearGradient(colors: [Color(red: 0.02, green: 0.12, blue: 0.19),
                                                 Color(red: 0.03, green: 0.26, blue: 0.29)],
                                       startPoint: .topLeading, endPoint: .bottomTrailing))
            .environment(\.colorScheme, .dark)
    }

    static func qr(_ data: LocalCertificate) -> CGImage? {
        guard data.canShare, let filter = CIFilter(name: "CIQRCodeGenerator") else { return nil }
        filter.setValue(Data(data.verificationUrl.utf8), forKey: "inputMessage")
        filter.setValue("M", forKey: "inputCorrectionLevel")
        guard let output = filter.outputImage else { return nil }
        let image = output.transformed(by: CGAffineTransform(scaleX: 6, y: 6))
        return CIContext().createCGImage(image, from: image.extent)
    }

    func pdf() throws -> Data {
        var bounds = CGRect(origin: .zero, size: Self.size)
        let bytes = NSMutableData()
        guard let writer = CGDataConsumer(data: bytes as CFMutableData),
              let context = CGContext(consumer: writer, mediaBox: &bounds, nil) else {
            throw CLIError(tr("无法创建 PDF", "Could not create PDF"))
        }
        ImageRenderer(content: self).render { _, draw in
            context.beginPDFPage(nil)
            draw(context)
            context.endPDFPage()
        }
        context.closePDF()
        return bytes as Data
    }
}
