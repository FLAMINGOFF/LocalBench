#!/bin/bash
# Build, mount and test a relocatable, offline Apple Silicon distribution.
set -euo pipefail
cd "$(dirname "$0")"
[[ $(uname -sm) == "Darwin arm64" ]] || { echo "Requires an Apple Silicon Mac." >&2; exit 1; }
command -v zstd >/dev/null || { echo "Install zstd to extract CPython." >&2; exit 1; }
work=$(mktemp -d "${TMPDIR:-/tmp}/LocalBench.XXXXXXXX")
stage="$work/stage"
app="$stage/LocalBench.app"
resources="$app/Contents/Resources"
runtime="$resources/runtime"
python="$runtime/bin/python3.12"
name=LocalBench-arm64.dmg
mount="$work/volume"
source Packaging/release-signing.sh
# macOS sometimes holds a just-copied volume for a few seconds.
detach_image() {
    local delay
    for delay in 1 2 4 8; do
        if hdiutil detach "$mount"; then return 0; fi
        sleep "$delay"
    done
    hdiutil detach "$mount"
}
cleanup() {
    finish_signing
    if [[ -d "$mount/LocalBench.app" ]]; then
        detach_image || return
    fi
    rm -rf "$work"
}
trap cleanup EXIT
prepare_signing
mkdir -p "$stage" "$mount" ../dist
if [[ -n "${LB_SPARKLE_PUBLIC_KEY:-}" ]]; then
    [[ "$sign_identity" != "-" ]] || { echo 'Sparkle releases require Developer ID signing'; exit 1; }
    export LB_SPARKLE_ROOT="$work/sparkle"
    bash Packaging/sparkle.sh "$LB_SPARKLE_ROOT"
fi
./build-app.sh "$app" 15.0
if [[ -n "${LB_SPARKLE_PUBLIC_KEY:-}" ]]; then
    framework="$app/Contents/Frameworks/Sparkle.framework"
    for service in "$framework/Versions/B/XPCServices/"*.xpc; do release_sign "$service"; done
    release_sign "$framework/Versions/B/Autoupdate"
    release_sign "$framework/Versions/B/Updater.app"
    release_sign "$framework"
fi
bash Packaging/widget.sh "$app"
release_sign_widget "$app/Contents/PlugIns/LocalBenchWidget.appex"
xcrun swiftc -O -target arm64-apple-macos15.0 -framework Accelerate -framework CoreML -framework Metal -framework MetalPerformanceShaders Tools/CheckupHardware.swift -o "$resources/localbench-hardware"
xcrun swiftc -parse-as-library -O -target arm64-apple-macos15.0 Packaging/media.swift -o "$app/Contents/MacOS/localbench-media"
xcrun clang -arch arm64 -mmacosx-version-min=15.0 -Os -Wall -Werror Packaging/launcher.c \
    -o "$app/Contents/MacOS/localbench"

cp ../LICENSE "$resources/LocalBench-LICENSE.txt"
echo "Fetching the pinned CPython runtime and its third-party notices"
archive=cpython-3.12.16%2B20261211-aarch64-apple-darwin-pgo%2Blto-full.tar.zst
sha=f73a5f7fa8539ea11608d28a237081790b43395b6a74b4f293f4fcd9b69a9de7
curl --fail --silent --show-error --location --retry 3 \
    "https://github.com/astral-sh/python-build-standalone/releases/download/20261211/$archive" \
    -o "$work/python.tar.zst"
(cd "$work" && echo "$sha  python.tar.zst" | shasum -a 256 -c -)
# BSD tar can finish a selective extraction before zstd writes the trailing
# padding. Complete decompression first so pipefail cannot race the reader.
zstd -d "$work/python.tar.zst" -o "$work/python.tar"
tar -xf "$work/python.tar" -C "$work" python/install python/licenses python/PYTHON.json
mv "$work/python/install" "$runtime"
mv "$work/python/licenses" "$work/python/PYTHON.json" "$resources/"

# Resolve for macOS 15 even on newer builders. Use wheels only and validate
# every hash before loading the packages into the application.
"$python" -I -B -m pip --isolated --disable-pip-version-check install \
    --target "$work/packages" --platform macosx_15_0_arm64 --only-binary=:all: \
    --report "$work/wheels.json" --require-hashes --no-compile -r Packaging/runtime.lock
mv "$work/packages/bin" "$work/scripts"
mv "$work/packages/"* "$runtime/lib/python3.12/site-packages/"
"$python" -I -B -m pip --isolated --disable-pip-version-check check
"$python" -I -B Packaging/runtime.py "$app"
echo "Bundling the pinned llama.cpp server, local libraries and license"
llama=llama-b13171-bin-macos-arm64.tar.gz
curl --fail --silent --show-error --location --retry 3 \
    "https://github.com/ggml-org/llama.cpp/releases/download/b13171/$llama" -o "$work/$llama"
(cd "$work" && echo "2aabc6be47f7287c30c734c6af2118a765b8e1db17bde84af3a34c134561d84b  $llama" | shasum -a 256 -c -)
tar -xzf "$work/$llama" -C "$work"
mkdir "$resources/llama"
(
    cd "$work/llama-b13171"
    cp -p LICENSE llama-server libllama-server-impl.dylib "$resources/llama/"
    # All dependencies are @rpath/*.1.dylib, with @loader_path as the run path.
    for library in *.1.dylib; do
        cp -pL "$library" "$resources/llama/$library"
    done
)
"$python" -I -B Packaging/inventory.py "$resources" "$work/wheels.json" "$sha" "2aabc6be47f7287c30c734c6af2118a765b8e1db17bde84af3a34c134561d84b"
for binary in "$resources/llama/"*.dylib "$resources/llama/llama-server"; do
    release_sign "$binary"
done
release_sign "$app/Contents/MacOS/localbench"
release_sign "$app/Contents/MacOS/localbench-media"
release_sign "$resources/localbench-hardware"
release_sign "$app"
notarize_release "$app"
codesign --verify --deep --strict --verbose "$app"

# Catch errors in native modules before spending time building the image.
mkdir "$work/preflight"
HOME="$work/preflight" "$app/Contents/MacOS/localbench" doctor --json > "$work/preflight.json"
env -i HOME="$work/preflight" PATH=/usr/bin:/bin HF_HUB_OFFLINE=1 \
    "$python" -I -B Packaging/verify.py "$app" "$work/preflight.json"
ln -s /Applications "$stage/Applications"
hdiutil create -volname LocalBench -format ULFO -fs HFS+ -srcfolder "$stage" "$work/$name"
notarize_release "$work/$name"
hdiutil verify "$work/$name"
hdiutil attach -readonly -nobrowse -mountpoint "$mount" "$work/$name"
[[ $(readlink "$mount/Applications") == /Applications ]]
installed="$work/安装测试 Applications/LocalBench.app"
ditto "$mount/LocalBench.app" "$installed"
detach_image

echo "Checking the installed copy with isolated user data"
cli="$installed/Contents/MacOS/localbench"
codesign --verify --deep --strict --verbose "$installed"
ln -s "$cli" "$work/localbench"
mkdir "$work/home"
(
    cd "$work/home"
    env -i HOME="$PWD" PATH=/usr/bin:/bin PYTHONHOME=/invalid PYTHONPATH=/invalid \
        "$work/localbench" doctor --json | tee "$work/doctor.json"
)
env -i HOME="$work/home" PATH=/usr/bin:/bin HF_HUB_OFFLINE=1 LOCALBENCH_TEST_GUI="${LOCALBENCH_TEST_GUI:-0}" \
    "$installed/Contents/Resources/runtime/bin/python3.12" -I -B \
    Packaging/verify.py "$installed" "$work/doctor.json"
if [[ "${LOCALBENCH_TEST_GUI:-0}" == 1 ]]; then
    env -i HOME="$work/home" PATH=/usr/bin:/bin \
        "$installed/Contents/Resources/runtime/bin/python3.12" -I -B Packaging/smoke_lab.py "$installed"
    env -i HOME="$work/home" PATH=/usr/bin:/bin \
        "$installed/Contents/Resources/runtime/bin/python3.12" -I -B Packaging/media_smoke.py "$cli"
fi
LOCALBENCH_CLI="$cli" LOCALBENCH_HOME="$work/state" PYTHONHOME=/invalid PYTHONPATH=/invalid \
    swift test
codesign --verify --deep --strict --verbose "$installed"
# Reuse the relocated copy for the separate network check in CI. The
# application is never executed from a mounted disk image.
if [[ -n "${LOCALBENCH_VERIFIED_APP:-}" ]]; then
    [[ ! -e "$LOCALBENCH_VERIFIED_APP" ]]
    ditto "$installed" "$LOCALBENCH_VERIFIED_APP"
fi
(cd "$work" && shasum -a 256 "$name" > "$name.sha256")
cp "$resources/LocalBench.cdx.json" "$work/$name.cdx.json"
cp "$resources/Third-Party Notices.txt" "$work/$name.licenses.txt"
"$python" -I -B Packaging/inventory.py "$work/$name"
mv "$work/$name" "$work/$name.sha256" "$work/$name.cdx.json" "$work/$name.licenses.txt" "$work/$name.build.json" ../dist/
echo "Verified dist/$name"
