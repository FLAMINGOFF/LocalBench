cask "localbench" do
  version "0.5.0"
  sha256 "98c075c94c04e3696fd89a4cd03c41b8740a85f382ec87101674b5b339c093de"

  url "https://github.com/FLAMINGOFF/LocalBench/releases/download/v#{version}/LocalBench-arm64.dmg"
  name "LocalBench"
  desc "Benchmark local language models on Apple Silicon"
  homepage "https://github.com/FLAMINGOFF/LocalBench"

  depends_on arch: :arm64
  depends_on macos: ">= :sequoia"

  app "LocalBench.app"
  binary "#{appdir}/LocalBench.app/Contents/MacOS/localbench"
end
