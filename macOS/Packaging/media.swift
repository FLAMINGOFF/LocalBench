// Built with swiftc -parse-as-library. Invoked explicitly in a private staging directory.
import AVFoundation
import Foundation
import ImageIO
import PDFKit
import UniformTypeIdentifiers

private enum ConversionError: Error { case invalidInput, invalidOutput }

@main
struct LocalBenchMedia {
    static func write(_ image: CGImage, _ index: Int, in folder: URL) throws {
        guard image.width > 0, image.height > 0, image.width <= 2048, image.height <= 2048 else {
            throw ConversionError.invalidOutput
        }
        let bytes = NSMutableData()
        guard let output = CGImageDestinationCreateWithData(bytes as CFMutableData, UTType.jpeg.identifier as CFString, 1, nil) else {
            throw ConversionError.invalidOutput
        }
        CGImageDestinationAddImage(output, image, [kCGImageDestinationLossyCompressionQuality: 0.9] as CFDictionary)
        guard CGImageDestinationFinalize(output), bytes.length <= 4 * 1024 * 1024 else {
            throw ConversionError.invalidOutput
        }
        try (bytes as Data).write(to: folder.appendingPathComponent("view-\(index).jpg"), options: .withoutOverwriting)
    }

    static func renderPage(_ url: URL, number: Int) throws {
        guard (1...10000).contains(number),
              let pdf = PDFDocument(data: try Data(contentsOf: url)), !pdf.isLocked,
              number <= pdf.pageCount, let page = pdf.page(at: number - 1)?.pageRef else {
            throw ConversionError.invalidInput
        }
        let box = page.getBoxRect(.cropBox)
        let rotated = page.rotationAngle % 180 != 0
        let w = rotated ? box.height : box.width
        let h = rotated ? box.width : box.height
        guard w.isFinite, h.isFinite, min(w, h) > 0, max(w, h) <= 100000 else {
            throw ConversionError.invalidInput
        }
        let scale = 1800 / max(w, h)
        let width = max(1, Int((scale * w).rounded()))
        let height = max(1, Int((scale * h).rounded()))
        guard let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
                                      bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else {
            throw ConversionError.invalidOutput
        }
        let rect = CGRect(x: 0, y: 0, width: CGFloat(width), height: CGFloat(height))
        context.setFillColor(gray: 1, alpha: 1)
        context.fill(rect)
        context.concatenate(page.getDrawingTransform(.cropBox, rect: rect, rotate: 0, preserveAspectRatio: true))
        context.drawPDFPage(page)
        guard let image = context.makeImage() else { throw ConversionError.invalidOutput }
        try write(image, 0, in: url.deletingLastPathComponent())
    }

    static func sampleVideo(_ url: URL, count: Int) async throws {
        guard (2...4).contains(count) else { throw ConversionError.invalidInput }
        // Forbid references to other files and network resources, including reference movies.
        let asset = AVURLAsset(url: url, options: [
            AVURLAssetReferenceRestrictionsKey: NSNumber(value: UInt16.max)
        ])
        let seconds = try await asset.load(.duration).seconds
        guard seconds.isFinite, seconds > 0, seconds <= 120,
              let track = try await asset.loadTracks(withMediaType: .video).first else {
            throw ConversionError.invalidInput
        }
        let size = try await track.load(.naturalSize)
        guard size.width > 0, size.height > 0, max(size.width, size.height) <= 8192,
              size.width * size.height <= 34_000_000 else { throw ConversionError.invalidInput }
        let generator = AVAssetImageGenerator(asset: asset)
        generator.appliesPreferredTrackTransform = true
        generator.maximumSize = CGSize(width: 1280, height: 1280)
        let tolerance = CMTime(seconds: min(0.1, seconds / Double(count) / 3), preferredTimescale: 60000)
        generator.requestedTimeToleranceBefore = tolerance
        generator.requestedTimeToleranceAfter = tolerance
        var previous = -Double.infinity
        for index in 0..<count {
            let time = seconds * (Double(index) + 0.5) / Double(count)
            let (image, actual) = try await generator.image(at: CMTime(seconds: time, preferredTimescale: 60000))
            guard actual.seconds > previous else { throw ConversionError.invalidInput }
            previous = actual.seconds
            try write(image, index, in: url.deletingLastPathComponent())
        }
    }

    static func main() async {
        do {
            let args = CommandLine.arguments
            guard args.count == 3, args[1].hasPrefix("/"), let number = Int(args[2]) else {
                throw ConversionError.invalidInput
            }
            let url = URL(fileURLWithPath: args[1])
            let file = try url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
            guard file.isRegularFile == true, file.isSymbolicLink != true,
                  let size = file.fileSize, (1...(128 * 1024 * 1024)).contains(size) else {
                throw ConversionError.invalidInput
            }
            switch url.lastPathComponent {
            case "source.pdf": try renderPage(url, number: number)
            case "source.mp4", "source.mov": try await sampleVideo(url, count: number)
            default: throw ConversionError.invalidInput
            }
        } catch {
            exit(1)
        }
    }
}
