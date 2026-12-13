// Standalone, bounded Apple Silicon kernel benchmark. No files, network, or external models.
import Accelerate
import CoreML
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

// A local .mlmodel representation of one LB-FFN-1 input row. Only fields
// defined by Apple's Core ML Model, FeatureTypes and NeuralNetwork schemas
// are encoded. No user-provided protobuf or code enters the compiler.
private enum CoreNetwork {
    static func varint(_ number: Int) -> Data {
        var n = number, bytes = Data()
        while n >= 128 {
            bytes.append(UInt8(n & 127) | 128)
            n >>= 7
        }
        bytes.append(UInt8(n))
        return bytes
    }

    static func integer(_ field: Int, _ value: Int) -> Data {
        varint(field << 3) + varint(value)
    }

    static func field(_ index: Int, _ bytes: Data) -> Data {
        varint((index << 3) | 2) + varint(bytes.count) + bytes
    }

    static func feature(_ name: String) -> Data {
        let array = integer(1, width) + integer(2, 65568) // FLOAT32
        return field(1, Data(name.utf8)) + field(3, field(5, array))
    }

    static func layer(_ input: String, _ output: String, _ params: Data) -> Data {
        var data = field(1, Data(("layer_" + output).utf8))
        data += field(2, Data(input.utf8))
        data += field(3, Data(output.utf8))
        data += params
        return field(1, data)
    }

    static func dense(_ values: [Float], _ inputs: Int, _ outputs: Int) -> Data {
        // Core ML expects row-major [outputs, inputs] instead of [inputs, outputs].
        var weights = [Float](repeating: 0, count: values.count)
        for i in 0..<inputs {
            for j in 0..<outputs { weights[j * inputs + i] = values[i * outputs + j] }
        }
        let packed = weights.withUnsafeBytes { Data($0) }
        let sizes = integer(1, inputs) + integer(2, outputs)
        return field(140, sizes + field(20, field(1, packed)))
    }

    static func file(_ net: Network) -> Data {
        let description = field(1, feature("features")) + field(10, feature("prediction"))
        var layers = layer("features", "up", dense(net.up, width, expansion))
        layers += layer("up", "relu", field(130, field(10, Data())))
        layers += layer("relu", "prediction", dense(net.down, expansion, width))
        return integer(1, 4) + field(2, description) + field(500, layers)
    }
}

// Core ML chooses actual execution devices. A CPU fallback is permitted,
// and this probe never reports the rate as verified Neural Engine execution.
@available(macOS 13.0, *)
func coreML(_ net: Network, reference: [Float], directory: URL) throws -> () throws -> Void {
    let source = directory.appendingPathComponent("network.mlmodel")
    try CoreNetwork.file(net).write(to: source, options: .atomic)
    let compiled = try MLModel.compileModel(at: source)
    let local = directory.appendingPathComponent("network.mlmodelc")
    try FileManager.default.moveItem(at: compiled, to: local)
    let config = MLModelConfiguration()
    config.computeUnits = .cpuAndNeuralEngine
    let model = try MLModel(contentsOf: local, configuration: config)
    let row = try MLMultiArray(shape: [NSNumber(value: width)], dataType: .float32)
    for i in 0..<width { row[i] = NSNumber(value: net.x[i]) }
    let feature = MLFeatureValue(multiArray: row)
    let input = try MLDictionaryFeatureProvider(dictionary: ["features": feature])
    let prediction = try model.prediction(from: input)
    guard let vector = prediction.featureValue(for: "prediction")?.multiArrayValue,
          vector.count == width else { throw Failure.invalid }
    var error: Float = 0, signal: Float = 0
    for i in 0..<width {
        let delta = reference[i] - vector[i].floatValue
        error += delta * delta
        signal += reference[i] * reference[i]
    }
    guard signal > 0, error.isFinite, error / signal < 0.001 else { throw Failure.invalid }
    return {
        try autoreleasepool {
            let result = try model.prediction(from: input)
            guard result.featureValue(for: "prediction")?.multiArrayValue?.count == width else {
                throw Failure.invalid
            }
        }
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
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer {
        if args[1] == "ane" { try? FileManager.default.removeItem(at: directory) }
    }
    let operation: () throws -> Void
    switch args[1] {
    case "cpu": operation = { net.forward(&h, &y) }
    case "gpu", "sustained": operation = try metal(net, reference: y)
    case "attention": operation = attention()
    case "ane":
        guard #available(macOS 13.0, *) else { throw Failure.unsupported }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
        operation = try coreML(net, reference: y, directory: directory)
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
