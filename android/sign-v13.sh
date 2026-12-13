#!/usr/bin/env bash
set -euo pipefail
umask 077
base="$(cd "$(dirname "$0")" && pwd)"
keys="${1:-$PWD/android_qiyu/private-signing}"
bt="${ANDROID_BT:?Set ANDROID_BT to Android SDK build-tools 35}"
expected=dab3b2a6fc5e8097d0f52ab895f6d5d9ee5862b88079993491af111c380ea619
cd "$base"
sha256sum -c SHA256SUMS
"$bt/zipalign" -c -p 4 QiYu-V13-unsigned.apk
test -r "$keys/qiyu.p12" && test -r "$keys/password" || exit 2
test ! -e QiYu-V13.apk || { echo "QiYu-V13.apk already exists"; exit 3; }
tmp=$(mktemp -d "$base/.verify.XXXXXXXX")
trap 'rm -f "$tmp/check.apk" "$tmp/check.apk.idsig"; rmdir "$tmp"' EXIT
"$bt/apksigner" sign --ks "$keys/qiyu.p12" --ks-pass "file:$keys/password" --ks-key-alias qiyu --out "$tmp/check.apk" QiYu-V13-unsigned.apk
result=$("$bt/apksigner" verify --verbose --print-certs "$tmp/check.apk")
actual=$(printf '%s\n' "$result" | awk '/^Signer #1 certificate SHA-256 digest:/ {print $NF}')
[[ "$actual" == "$expected" ]] || { echo "Certificate differs from V13"; exit 4; }
"$bt/zipalign" -c -p 4 "$tmp/check.apk"
mv "$tmp/check.apk" QiYu-V13.apk
sha256sum QiYu-V13.apk
