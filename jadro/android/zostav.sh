#!/bin/bash
# zostav.sh <výstupný priečinok> [číslo vydania]: obal Redimo Domov pre Android, len nástroje Android SDK a Java, bez siete.
# Jediná cudzia knižnica je ZXing core 3.5.3 (Apache 2.0, https://repo1.maven.org/maven2/com/google/zxing/core/3.5.3/) na čítanie QR kódu, overuje sa jej odtlačok.
# Vznikne skúšobná verzia, podpísaná kľúčom, ktorý si vytvorí a po zostavení zahodí. SKUSKA_KLUC=<súbor> si ho nechá, aby sa dala vyskúšať aktualizácia z jedného vydania na druhé.
# Skúšobná verzia má vždy iné meno balíka (SKUSKA_BALIK). Ostré meno smie Android prvýkrát uvidieť až s naším podpisom, inak ho Google odmietne zaregistrovať.
# S OSTRE=1 vznikne nepodpísaný balík. Podpisuje sa mimo tohto stroja kľúčom vydavateľa, v podpis.sha256 je odtlačok jeho certifikátu.
set -euo pipefail
TU=$(cd "$(dirname "$0")" && pwd); VON=${1:?výstupný priečinok}; CISLO=${2:-10}; SDK=${ANDROID_SDK:-/opt/android-sdk}; N=$SDK/build-tools/34.0.0; JAR=$SDK/platforms/android-34/android.jar
QR=${ZXING:-/opt/android-lib/zxing-core-3.5.3.jar}; echo "8d8064c1636fdaef7189dd9055c7d59950a8940a12f2293956446ec3c109fd82  $QR" | sha256sum -c --quiet || { echo "knižnica QR nesedí"; exit 1; }
P=$(mktemp -d); trap 'rm -rf "$P"' EXIT; mkdir -p "$VON" "$P/res" "$P/assets" "$P/gen" "$P/triedy" "$P/dex"; STAT=$TU/../aplikacia/static
cp -r "$TU/res/." "$P/res/"; cp "$TU/assets/uvod.html" "$TU/assets/ZXing-LICENSE.txt" "$P/assets/"; cp "$STAT/instrument-sans-latin.woff2" "$P/assets/pismo.woff2"
if [ -n "${SKUSKA_CA:-}" ]; then  # len skúšobná verzia smie veriť aj certifikátu skúšobného portálu
  [ -z "${OSTRE:-}" ] || { echo "ostré vydanie verí len certifikátom Androidu"; exit 1; }
  mkdir -p "$P/res/raw"; cp "$SKUSKA_CA" "$P/res/raw/skuska_ca.pem"; sed -i 's#<certificates src="system"/>#&<certificates src="@raw/skuska_ca"/>#' "$P/res/xml/siet.xml"
fi
mkdir -p "$P/res/mipmap-xxxhdpi" "$P/res/drawable-xxxhdpi"; cp "$STAT/domov-odznak-96.png" "$P/res/drawable-xxxhdpi/odznak.png"; cp "$STAT/domov-192.png" "$P/res/mipmap-xxxhdpi/ikona.png"; cp "$STAT/domov-maskable-512.png" "$P/res/mipmap-xxxhdpi/ikona_popredie.png"
"$N/aapt2" compile --dir "$P/res" -o "$P/res.zip"
MENO_BALIKA=(); [ -n "${OSTRE:-}" ] || MENO_BALIKA=(--rename-manifest-package "${SKUSKA_BALIK:-sk.redimo.domov.skuska}")
"$N/aapt2" link "${MENO_BALIKA[@]}" -o "$P/z.apk" -I "$JAR" --manifest "$TU/AndroidManifest.xml" --java "$P/gen" -A "$P/assets" --min-sdk-version 26 --target-sdk-version 35 --version-code "$CISLO" --version-name "1.$CISLO" "$P/res.zip"
find "$TU/src" "$P/gen" -name '*.java' > "$P/zdroje"
javac -encoding UTF-8 -Xlint:all,-options,-deprecation,-classfile -Werror -source 11 -target 11 -classpath "$JAR:$QR" -d "$P/triedy" @"$P/zdroje"
find "$P/triedy" -name '*.class' > "$P/zoznam"; "$N/d8" --release --min-api 26 --lib "$JAR" --output "$P/dex" @"$P/zoznam" "$QR"
(cd "$P/dex" && zip -q "$P/z.apk" classes.dex); "$N/zipalign" -p -f 4 "$P/z.apk" "$P/zar.apk"
if [ -n "${OSTRE:-}" ]; then MENO=redimo-domov-nepodpisany.apk; cp "$P/zar.apk" "$VON/$MENO"; PODPIS=$(tr -d '\r\n' < "$TU/podpis.sha256")
else
  MENO=redimo-domov-skuska.apk; J=${SKUSKA_KLUC:-$P/skuska.jks}; H=$J.heslo
  [ -s "$J" ] || { head -c 24 /dev/urandom | base64 | tr -d '/+=' | tr -d '\n' > "$H"; keytool -genkeypair -keystore "$J" -storepass:file "$H" -keypass:file "$H" -alias skuska -keyalg EC -groupname secp256r1 -validity 30 -dname "CN=skuska" 2>/dev/null; }
  "$N/apksigner" sign --ks "$J" --ks-pass "file:$H" --min-sdk-version 26 --out "$VON/$MENO" "$P/zar.apk"
  PODPIS=$("$N/apksigner" verify --min-sdk-version 26 --print-certs "$VON/$MENO" | sed -n 's/^Signer #1 certificate SHA-256 digest: //p')
fi
# Popis vydania pre portál: číslo, najstarší Android, odtlačok podpisu (pre QR kód na prípravu tabletu) a odtlačok zdroja, aby sa nezabudlo zostaviť znova.
PODPIS=$(printf %s "$PODPIS" | xxd -r -p | base64 -w0 | tr '+/' '-_' | tr -d '=')
ZDROJ=$(cd "$TU" && find . -type f ! -path './test/*' | LC_ALL=C sort | xargs -d '\n' sha256sum | sha256sum | cut -c1-64)
[ ${#PODPIS} = 43 ] && printf '{"cislo": %s, "android": 26, "podpis": "%s", "zdroj": "%s"}\n' "$CISLO" "$PODPIS" "$ZDROJ" > "$VON/obal.json"
"$N/aapt2" dump badging "$VON/$MENO" | grep -E "^(package|sdkVersion|targetSdkVersion|uses-permission|launchable)" ; ls -l "$VON/$MENO" | awk '{print $5" bajtov"}'; sha256sum "$VON/$MENO"
