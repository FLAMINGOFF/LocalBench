import AppKit
import BenchCore
import SwiftUI
import UniformTypeIdentifiers

private let ink = Color(red: 0.045, green: 0.16, blue: 0.19)
private let mint = Color(red: 0.40, green: 0.95, blue: 0.81)
private let paperSize = CGSize(width: 1080, height: 880)
private let cardSize = CGSize(width: 1000, height: 560)
private let rowsPerPage = 8

private func attribution(_ report: LabReport, imported: Bool) -> String {
    var notes = [String]()
    if report.synthetic { notes.append(tr("合成回放", "Simulated")) }
    if imported { notes.append(tr("外部数据 · 未核实", "Imported · unverified")) }
    if report.status != "complete" { notes.append(label(report.status)) }
    return notes.isEmpty ? tr("本机记录", "Local run") : notes.joined(separator: " · ")
}

@MainActor
struct LabExports: View {
    @EnvironmentObject private var app: Workspace
    @State private var choice = ""
    @State private var copied = false
    @State private var preview = false
    let report: LabReport

    private var selected: String {
        let models = report.chartModels
        return models.contains(choice) ? choice : (models.first ?? "")
    }
    private var pageCount: Int { max(1, (report.rows.count + rowsPerPage - 1) / rowsPerPage) }

    private var card: some View {
        ShareCard(report: report, model: selected, imported: app.labImported)
            .environment(\.colorScheme, .light)
    }

    var body: some View {
        Panel(tr("报告与分享卡", "Reports and share card"), icon: "photo.on.rectangle") {
            HStack {
                Text(tr("完整报告", "Report")).font(.headline)
                Spacer()
                Button(tr("保存 PDF…", "Save PDF…")) { savePDF() }
                Button(tr("保存 PNG…", "Save PNG…")) { saveImages() }
            }
            Divider()
            Picker(tr("分享模型", "Card model"), selection: Binding(
                get: { selected }, set: { choice = $0; copied = false }
            )) {
                ForEach(report.chartModels, id: \.self) { model in
                    Text(model).tag(model)
                }
            }
            HStack {
                Button(tr("预览分享卡", "Preview card")) { preview = true }
                Button(tr("保存卡片…", "Save card…")) { saveCard() }
                Spacer()
                Button { copyCard() } label: {
                    Label(copied ? tr("已复制", "Copied") : tr("复制分享卡", "Copy share card"),
                          systemImage: copied ? "checkmark" : "doc.on.doc")
                }.buttonStyle(.borderedProminent)
            }
            Text(tr("图片包含模型与设备信息。仅保存文件或复制到剪贴板，不会自动发布。",
                    "Images include model and device details. Saving or copying a card never publishes it."))
                .font(.caption).foregroundStyle(.secondary)
        }
        .sheet(isPresented: $preview) {
            VStack(alignment: .trailing) {
                card.scaleEffect(0.74).frame(width: 740, height: 415)
                Button(tr("完成", "Done")) { preview = false }.keyboardShortcut(.cancelAction)
            }.padding(20)
        }
    }

    private func page(_ index: Int) -> some View {
        ReportPageImage(report: report, imported: app.labImported, index: index, pages: pageCount)
            .environment(\.colorScheme, .light)
    }

    private func target(_ name: String, type: UTType) -> URL? {
        let dialog = NSSavePanel()
        dialog.allowedContentTypes = [type]
        dialog.nameFieldStringValue = name
        return dialog.runModal() == .OK ? dialog.url : nil
    }

    private func copyCard() {
        do {
            let data = try labPNG(card)
            let pasteboard = NSPasteboard.general
            pasteboard.clearContents()
            copied = pasteboard.setData(data, forType: .png)
            if !copied { app.notice = tr("写入剪贴板失败", "Could not copy image") }
        } catch { app.notice = error.localizedDescription }
    }

    private func saveCard() {
        guard let url = target("LocalBench-card.png", type: .png) else { return }
        do { try labPNG(card).write(to: url, options: .atomic) }
        catch { app.notice = error.localizedDescription }
    }

    private func saveImages() {
        do {
            if pageCount == 1 {
                guard let url = target("LocalBench.png", type: .png) else { return }
                try labPNG(page(0)).write(to: url, options: .atomic)
            } else {
                let panel = NSOpenPanel()
                panel.canChooseDirectories = true
                panel.canChooseFiles = false
                panel.canCreateDirectories = true
                panel.message = tr("每页保存为一张图片，将新建一个文件夹。",
                                   "Each page will be saved as an image in a new folder.")
                guard panel.runModal() == .OK, let folder = panel.url else { return }
                let dir = folder.appendingPathComponent("LocalBench-" + String(UUID().uuidString.prefix(8)))
                try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: false)
                for i in 0..<pageCount {
                    try autoreleasepool {
                        let output = dir.appendingPathComponent(String(format: "page-%03d.png", i + 1))
                        try labPNG(page(i)).write(to: output, options: .atomic)
                    }
                }
                NSWorkspace.shared.activateFileViewerSelecting([dir])
            }
        } catch { app.notice = error.localizedDescription }
    }

    private func savePDF() {
        guard let url = target("LocalBench.pdf", type: .pdf) else { return }
        var box = CGRect(origin: .zero, size: paperSize)
        let buffer = NSMutableData()
        guard let consumer = CGDataConsumer(data: buffer as CFMutableData),
              let context = CGContext(consumer: consumer, mediaBox: &box, nil)
        else {
            app.notice = tr("无法创建 PDF", "Could not create PDF")
            return
        }
        for index in 0..<pageCount {
            let renderer = ImageRenderer(content: page(index))
            renderer.render { _, draw in
                context.beginPDFPage(nil)
                draw(context)
                context.endPDFPage()
            }
        }
        context.closePDF()
        do { try (buffer as Data).write(to: url, options: .atomic) }
        catch { app.notice = error.localizedDescription }
    }
}

@MainActor
func labPNG<Content: View>(_ view: Content) throws -> Data {
    let renderer = ImageRenderer(content: view)
    renderer.scale = 2
    guard let image = renderer.cgImage,
          let data = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:])
    else { throw CLIError(tr("生成图片失败", "Could not render image")) }
    return data
}

@MainActor
struct ShareCard: View {
    let report: LabReport
    let model: String
    let imported: Bool

    var body: some View {
        let data = LabCardData(report: report, model: model)
        VStack(alignment: .leading, spacing: 16) {
            header
            Spacer()
            Text(model).font(.system(size: 38, weight: .bold))
                .lineLimit(1).minimumScaleFactor(0.48).truncationMode(.middle)
            Text(deviceLine).font(.system(size: 19))
                .foregroundStyle(Color.white.opacity(0.78)).lineLimit(1)
            speedLine(data)
            metrics(data)
            Spacer()
            footer
        }
        .monospacedDigit().padding(44)
        .frame(width: cardSize.width, height: cardSize.height)
        .foregroundStyle(Color.white)
        .background(LinearGradient(colors: [ink, Color(red: 0.045, green: 0.30, blue: 0.30)],
                                   startPoint: .topLeading, endPoint: .bottomTrailing))
    }

    private var header: some View {
        HStack {
            Image(systemName: "chart.bar.fill").foregroundStyle(mint)
            Text("LocalBench").bold()
            Spacer()
            Text(attribution(report, imported: imported))
                .font(.system(size: 17, weight: .medium))
                .padding(.horizontal, 14).padding(.vertical, 6)
                .background(Color.white.opacity(0.13), in: Capsule())
        }.font(.system(size: 26))
    }

    private var deviceLine: String {
        let chip: String = report.device?.chip ?? "—"
        let physical: Double? = report.device?.physical
        let ram: Double? = physical.map { $0 / 1_073_741_824.0 }
        let capacity = labValue(ram, "GiB RAM", digits: 0)
        return [chip, capacity, labBackend(report.backend)].joined(separator: "   /   ")
    }

    private func speedLine(_ data: LabCardData) -> some View {
        let suite: String = data.speedSuite.map { labTitle($0) }
            ?? tr("未测生成速度", "Generation not measured")
        return HStack(alignment: .firstTextBaseline, spacing: 12) {
            Text(labValue(data.speed)).font(.system(size: 82, weight: .bold, design: .rounded))
            Text("token/s").font(.system(size: 26, weight: .medium))
            Spacer()
            Text(suite).font(.system(size: 18))
            if data.estimated { Text(tr("估算", "Estimated")).font(.system(size: 18)) }
        }.foregroundStyle(mint)
    }

    private func metrics(_ data: LabCardData) -> some View {
        let peak: Double? = data.peakMemoryBytes.map { $0 / 1_073_741_824.0 }
        let rate: Double? = data.judged > 0 ? Double(data.passed) / Double(data.judged) * 100.0 : nil
        let counts: String = data.judged > 0 ? " · \(data.passed)/\(data.judged)" : ""
        let title: String = tr("通过率", "Pass rate") + counts
        return HStack(spacing: 12) {
            item(tr("首段等待", "First text"), labValue(data.ttft, "s", digits: 3))
            item(tr("整机峰值内存", "Peak system RAM"), labValue(peak, "GiB", digits: 1))
            item(tr("平均功耗", "Mean power"), labValue(data.power, "W", digits: 1))
            item(title, labValue(rate, "%", digits: 1))
        }
    }

    private var footer: some View {
        let version: String = report.version ?? "—"
        let date = String(report.created.prefix(10))
        let stamp: String = "v\(version)   ·   \(date)"
        return HStack {
            Text(tr("仅汇总完整评测，缺失项以破折号表示。", "Complete suites only. Dashes indicate missing values."))
            Spacer()
            Text(stamp)
        }.font(.system(size: 15)).foregroundStyle(Color.white.opacity(0.75))
    }

    private func item(_ title: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title).font(.system(size: 16)).foregroundStyle(.white.opacity(0.75))
                .lineLimit(1).minimumScaleFactor(0.65)
            Text(value).font(.system(size: 26, weight: .semibold, design: .rounded))
                .lineLimit(1).minimumScaleFactor(0.6)
        }.padding(15).frame(maxWidth: .infinity, alignment: .leading)
            .background(.white.opacity(0.08), in: RoundedRectangle(cornerRadius: 12))
    }
}

@MainActor
private struct ReportPageImage: View {
    let report: LabReport
    let imported: Bool
    let index, pages: Int

    var body: some View {
        let start = index * rowsPerPage
        let end = min(report.rows.count, start + rowsPerPage)
        VStack(alignment: .leading, spacing: 12) {
            header
            ForEach(start..<end, id: \.self) { i in
                line(report.rows[i])
                Divider()
            }
            Spacer()
            footer
        }
        .padding(40)
        .frame(width: paperSize.width, height: paperSize.height, alignment: .topLeading)
        .foregroundStyle(ink).background(.white).monospacedDigit()
    }

    @ViewBuilder
    private var header: some View {
        HStack {
            Text("LocalBench").font(.system(size: 32, weight: .bold))
            Text(tr("评测实验室", "Benchmark Lab")).font(.title2)
            Spacer()
            Text(attribution(report, imported: imported)).foregroundStyle(.teal)
        }
        let chip: String = report.device?.chip ?? "—"
        let device: [String] = [chip, labBackend(report.backend), labDate(report.created)]
        Text(device.joined(separator: "  ·  ")).font(.system(size: 17))
        Divider()
        HStack(spacing: 16) {
            cell(tr("模型与任务", "Model and suite"), width: 320)
            cell(tr("主要指标", "Primary metric"), width: 245)
            cell("TTFT", width: 105)
            cell(tr("通过 / 已判", "Pass / graded"), width: 120)
            cell(tr("错误数", "Errors"), width: 100)
        }.font(.headline).foregroundStyle(.secondary)
    }

    @ViewBuilder
    private var footer: some View {
        Text(tr("显示各轮均值，未验证与错误样本不计入通过率。模型使用的分词器和实际输出量可能不同。",
                "Means across repetitions. Unverified samples and errors are outside the graded total. Tokenization and output lengths may differ."))
            .font(.callout).foregroundStyle(.secondary)
        HStack {
            Text("v" + (report.version ?? "—"))
            Spacer()
            Text("\(index + 1) / \(pages)")
        }.font(.headline)
    }

    private func cell(_ value: String, width: CGFloat) -> some View {
        Text(value).lineLimit(1).minimumScaleFactor(0.7)
            .frame(width: width, alignment: .leading)
    }

    private func line(_ row: LabRow) -> some View {
        let keys = ["stress": "throughput_tps", "startup": "cold_s",
                    "performance": "generation_tps", "soak": "generation_tps",
                    "embedding": "recall_at_1", "reranker": "mrr"]
        let key = keys[row.suite] ?? "accuracy"
        return HStack(spacing: 16) {
            VStack(alignment: .leading, spacing: 3) {
                cell(row.model, width: 320).font(.headline)
                cell(labTitle(row.suite) + " · " + label(row.status), width: 320).foregroundStyle(.secondary)
            }
            VStack(alignment: .leading, spacing: 3) {
                cell(labValue(row.metrics[key]?.mean, digits: 3), width: 245).font(.headline)
                cell(labMetricTitle(key), width: 245).foregroundStyle(.secondary)
            }
            cell(labValue(row.metrics["ttft_s"]?.mean, "s", digits: 3), width: 105)
            cell(row.judged > 0 ? "\(row.passed) / \(row.judged)" : "—", width: 120)
            cell(String(row.errors), width: 100)
        }.frame(height: 48)
    }
}
