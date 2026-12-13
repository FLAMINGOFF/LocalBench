#!/bin/bash
# A signing-capable release requires both the distribution identity and a long-lived EdDSA key.
set -euo pipefail
destination=$1
mkdir -p "$destination"
curl -fLsS --retry 3 --proto '=https' \
  https://github.com/sparkle-project/Sparkle/releases/download/2.10.1/Sparkle-2.10.1.tar.xz \
  -o "$destination/archive.tar.xz"
(
  cd "$destination"
  echo '1a856d2a9edb8e628de88121d7be04cf0e2167f8641650b78fca00b14244cf27  archive.tar.xz' | shasum -a 256 -c -
  tar -xJf archive.tar.xz
  codesign --verify --deep --strict Sparkle.framework
)
