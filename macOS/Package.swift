// swift-tools-version: 5.9

import PackageDescription

let package = Package(
    name: "LocalBench",
    platforms: [.macOS(.v13)],
    products: [.executable(name: "LocalBench", targets: ["LocalBench"])],
    targets: [
        .target(name: "BenchCore"),
        .executableTarget(name: "LocalBench", dependencies: ["BenchCore"]),
        .testTarget(name: "BenchCoreTests", dependencies: ["BenchCore"]),
        .testTarget(name: "LocalBenchTests", dependencies: ["LocalBench", "BenchCore"])
    ]
)
