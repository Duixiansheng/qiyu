#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
: "${ANDROID_JAR:?Set ANDROID_JAR to platforms/android-35/android.jar}"
: "${ANDROID_BT:?Set ANDROID_BT to Android SDK build-tools 35.0.0}"
: "${JAVA_HOME:?Set JAVA_HOME to a full JDK}"
: "${QIYU_KEYSTORE:?Set QIYU_KEYSTORE to your private PKCS12 signing key}"
: "${QIYU_PASSWORD_FILE:?Set QIYU_PASSWORD_FILE to a private file containing the signing password}"
export PATH="$JAVA_HOME/bin:$PATH"
ZXING=lib/zxing-core-3.5.3.jar
test -f "$ZXING"
B=build
mkdir -p "$B"/{compiled,gen,classes,dex}
"$ANDROID_BT/aapt2" compile --dir res -o "$B/compiled/res.zip"
"$ANDROID_BT/aapt2" link -I "$ANDROID_JAR" --manifest AndroidManifest.xml --java "$B/gen" -o "$B/resources.apk" "$B/compiled/res.zip"
find src "$B/gen" -name '*.java' -print >"$B/java-files"
"$JAVA_HOME/bin/javac" -encoding UTF-8 -source 8 -target 8 -Xlint:-options -classpath "$ANDROID_JAR:$ZXING" -d "$B/classes" @"$B/java-files"
"$JAVA_HOME/bin/jar" cf "$B/classes.jar" -C "$B/classes" .
"$ANDROID_BT/d8" --min-api 23 --lib "$ANDROID_JAR" --output "$B/dex" "$B/classes.jar" "$ZXING"
cp "$B/resources.apk" "$B/unsigned.apk"
zip -q -j "$B/unsigned.apk" "$B/dex/classes.dex"
"$ANDROID_BT/zipalign" -f -p 4 "$B/unsigned.apk" "$B/aligned.apk"
"$ANDROID_BT/apksigner" sign --ks "$QIYU_KEYSTORE" --ks-pass "file:$QIYU_PASSWORD_FILE" --ks-key-alias qiyu --out "$B/QiYu.apk" "$B/aligned.apk"
"$ANDROID_BT/apksigner" verify --verbose --print-certs "$B/QiYu.apk"
"$ANDROID_BT/zipalign" -c -p 4 "$B/QiYu.apk"
