cask "localbench" do
  version "0.7.0"
  sha256 "8082ae9b9da9564ac9ad76c4252cde156eea630a35614652057ea7226393432a"

  url "https://github.com/FLAMINGOFF/LocalBench/releases/download/v#{version}/LocalBench-arm64.dmg"
  name "LocalBench"
  desc "Benchmark local language models on Apple Silicon"
  homepage "https://github.com/FLAMINGOFF/LocalBench"

  depends_on arch: :arm64
  depends_on macos: :sequoia

  app "LocalBench.app"
  binary "#{appdir}/LocalBench.app/Contents/MacOS/localbench"
end
