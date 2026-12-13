cask "localbench" do
  version "0.6.0"
  sha256 "021bf90066208c0b8810a8998970d01a67112c1b1255f672818b798d1abe4e7f"

  url "https://github.com/FLAMINGOFF/LocalBench/releases/download/v#{version}/LocalBench-arm64.dmg"
  name "LocalBench"
  desc "Benchmark local language models on Apple Silicon"
  homepage "https://github.com/FLAMINGOFF/LocalBench"

  depends_on arch: :arm64
  depends_on macos: :sequoia

  app "LocalBench.app"
  binary "#{appdir}/LocalBench.app/Contents/MacOS/localbench"
end
