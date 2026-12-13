// Standalone, bounded Apple Silicon kernel benchmark. No files, network, or external models.
import Accelerate
import CryptoKit
import Foundation
import Metal
import MetalPerformanceShaders

enum Failure: Error { case unsupported, invalid, failed }

let batch = 64, width = 512, expansion = 2048
let window = 32768, dim = 256
struct Generator {
    var state: UInt32 = 0x4C42
    mutating func values(_ count: Int) -> [Float] {
        var data = [Float](repeating: 0, count: count)
        for i in data.indices {
            state = state &* 1664525 &+ 1013904223
            data[i] = Float(Int(state >> 24) - 128) / 4096
        }
        return data
    }
}

// A frozen FP32 feed-forward network. Inputs are part of its reference digest.
struct Network {
    let x, up, down: [Float]
    let digest: String
    init() {
        var random = Generator()
        x = random.values(batch * width)
        up = random.values(width * expansion)
        down = random.values(expansion * width)
        var hash = SHA256()
        for v in [x, up, down] { v.withUnsafeBytes { hash.update(bufferPointer: $0) } }
        digest = hash.finalize().map { String(format: "%02x", $0) }.joined()
    }

    func forward(_ h: inout [Float], _ y: inout [Float]) {
        cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasNoTrans, Int32(batch), Int32(expansion),
                    Int32(width), 1, x, Int32(width), up, Int32(expansion), 0, &h, Int32(expansion))
        for i in h.indices { h[i] = max(0, h[i]) }
        cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasNoTrans, Int32(batch), Int32(width),
                    Int32(expansion), 1, h, Int32(expansion), down, Int32(width), 0, &y, Int32(width))
    }
}

func metal(_ net: Network, reference: [Float]) throws -> () throws -> Void {
    guard let device = MTLCreateSystemDefaultDevice(), MPSSupportsMTLDevice(device),
          let queue = device.makeCommandQueue() else { throw Failure.unsupported }
    func matrix(_ rows: Int, _ cols: Int, _ values: [Float]? = nil) throws -> MPSMatrix {
        let descriptor = MPSMatrixDescriptor(rows: rows, columns: cols, rowBytes: cols * 4, dataType: .float32)
        let length = rows * cols * 4
        guard let storage = device.makeBuffer(length: length, options: .storageModeShared) else {
            throw Failure.failed
        }
        if let values {
            values.withUnsafeBytes { storage.contents().copyMemory(from: $0.baseAddress!, byteCount: length) }
        }
        return MPSMatrix(buffer: storage, descriptor: descriptor)
    }
    let x = try matrix(batch, width, net.x)
    let up = try matrix(width, expansion, net.up)
    let down = try matrix(expansion, width, net.down)
    let h = try matrix(batch, expansion)
    let y = try matrix(batch, width)
    let first = MPSMatrixMultiplication(device: device, resultRows: batch,
                                       resultColumns: expansion, interiorColumns: width)
    let second = MPSMatrixMultiplication(device: device, resultRows: batch,
                                        resultColumns: width, interiorColumns: expansion)
    let source = """
    #include <metal_stdlib>
    using namespace metal;
    kernel void relu(device float* x [[buffer(0)]], uint i [[thread_position_in_grid]]) {
        x[i] = max(0.0f, x[i]);
    }
    """
    let library = try device.makeLibrary(source: source, options: nil)
    guard let relu = library.makeFunction(name: "relu") else { throw Failure.failed }
    let pipeline = try device.makeComputePipelineState(function: relu)
    func forward() throws {
        try autoreleasepool {
            guard let command = queue.makeCommandBuffer() else { throw Failure.failed }
            first.encode(commandBuffer: command, leftMatrix: x, rightMatrix: up, resultMatrix: h)
            guard let encoder = command.makeComputeCommandEncoder() else { throw Failure.failed }
            encoder.setComputePipelineState(pipeline)
            encoder.setBuffer(h.data, offset: 0, index: 0)
            encoder.dispatchThreads(MTLSize(width: batch * expansion, height: 1, depth: 1),
                                    threadsPerThreadgroup: MTLSize(width: pipeline.threadExecutionWidth, height: 1, depth: 1))
            encoder.endEncoding()
            second.encode(commandBuffer: command, leftMatrix: h, rightMatrix: down, resultMatrix: y)
            command.commit()
            command.waitUntilCompleted()
            guard command.status == .completed else { throw Failure.failed }
        }
    }
    try forward()
    let output = y.data.contents().assumingMemoryBound(to: Float.self)
    guard reference.indices.allSatisfy({ abs(reference[$0] - output[$0]) < 0.00002 }) else {
        throw Failure.invalid
    }
    return forward
}

func attention() -> () throws -> Void {
    var random = Generator()
    let keys = random.values(window * dim)
    let values = random.values(window * dim)
    let query = random.values(dim)
    var scores = [Float](repeating: 0, count: window)
    var weights = scores, output = [Float](repeating: 0, count: dim)
    return {
        cblas_sgemv(CblasRowMajor, CblasNoTrans, Int32(window), Int32(dim), 1 / 16.0,
                    keys, Int32(dim), query, 1, 0, &scores, 1)
        var n = Int32(window)
        vvexpf(&weights, scores, &n)
        let total = cblas_sasum(n, weights, 1)
        guard total.isFinite, total > 0 else { throw Failure.invalid }
        cblas_sgemv(CblasRowMajor, CblasTrans, Int32(window), Int32(dim), 1 / total,
                    values, Int32(dim), weights, 1, 0, &output, 1)
        guard output[0].isFinite else { throw Failure.invalid }
    }
}

func run() throws {
    let args = CommandLine.arguments
    let parent = getppid()
    guard args.count == 3, let seconds = Int(args[2]), [1, 3, 5, 60, 300].contains(seconds) else {
        throw Failure.invalid
    }
    let net = Network()
    var h = [Float](repeating: 0, count: batch * expansion)
    var y = [Float](repeating: 0, count: batch * width)
    net.forward(&h, &y)
    guard y.allSatisfy({ $0.isFinite }), y.contains(where: { abs($0) > 0.001 }) else {
        throw Failure.invalid
    }
    let operation: () throws -> Void
    switch args[1] {
    case "cpu": operation = { net.forward(&h, &y) }
    case "gpu", "sustained": operation = try metal(net, reference: y)
    case "attention": operation = attention()
    default: throw Failure.invalid
    }
    try operation()
    var windows: [[String: Any]] = []
    for _ in 0..<seconds {
        let started = DispatchTime.now().uptimeNanoseconds
        var count = 0, elapsed: UInt64 = 0
        repeat {
            guard getppid() == parent, parent > 1 else { throw Failure.failed }
            try operation()
            count += 1
            elapsed = DispatchTime.now().uptimeNanoseconds - started
        } while elapsed < 1_000_000_000
        windows.append(["operations": count, "elapsed_ns": elapsed])
    }
    let result: [String: Any] = ["protocol": "LB-FFN-1", "phase": args[1],
                                 "digest": net.digest, "windows": windows]
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: result))
}

do {
    try run()
} catch {
    exit(2)
}
