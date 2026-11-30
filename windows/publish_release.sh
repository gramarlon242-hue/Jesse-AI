#!/usr/bin/env bash
# Publish a built installer on the windows-downloads branch and roll out a signed latest.json.
# Usage: publish_release.sh <remote-url> <version> <dist-folder> <signing-key.pem> [raw-download-root]
# Same two steps as the manual releases: "Package Jesse AI <v>" (installer), then "Roll out" (manifest).
set -euo pipefail

remote=$1 version=$2 dist=$(cd "$3" && pwd) key=$4 raw=${5:-}
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# Only latest.json is checked out; the old installers (about 45 MB each) are never downloaded.
git clone --quiet --depth 1 --filter=blob:none --no-checkout --branch windows-downloads "$remote" "$work/downloads"
cd "$work/downloads"
git sparse-checkout set --no-cone /latest.json
git checkout --quiet windows-downloads
git config user.name "Jesse AI"
git config user.email "297714112+gramarlon242-hue@users.noreply.github.com"

if git cat-file -e "HEAD:v$version/JesseAI-Setup-x64.exe" 2>/dev/null; then
  echo "::error::v$version staat al op windows-downloads. Verhoog de versie."
  exit 1
fi

mkdir -p "v$version"
cp "$dist/JesseAI-Setup-x64.exe" "$dist/JesseAI-Setup-x64.exe.sha256" "v$version/"
git add --sparse "v$version"
git commit --quiet -m "Package Jesse AI $version for Windows"
git push --quiet origin windows-downloads
commit=$(git rev-parse HEAD)
echo "Installer gepubliceerd in commit $commit"

# Check that the exact address the apps download from serves the new installer before rolling out.
if [ -n "$raw" ]; then
  expected=$(stat -c %s "$dist/JesseAI-Setup-x64.exe")
  for attempt in 1 2 3 4 5 6 7 8 9 10; do
    size=$(curl -sfL --max-time 120 "$raw/$commit/v$version/JesseAI-Setup-x64.exe" | wc -c || true)
    [ "$size" = "$expected" ] && break
    echo "Installer nog niet downloadbaar (poging $attempt), even wachten..."
    sleep 15
  done
  if [ "$size" != "$expected" ]; then
    echo "::error::Het gepubliceerde installatiebestand is niet downloadbaar; latest.json is niet bijgewerkt."
    exit 1
  fi
fi

python3 "$here/sign_update.py" --key "$key" --version "$version" --commit "$commit" \
  --installer "$dist/JesseAI-Setup-x64.exe" --output latest.json
git add latest.json
git commit --quiet -m "Roll out the signed $version Windows update"
git push --quiet origin windows-downloads
echo "Versie $version is uitgerold. Jesse-apps installeren hem bij de volgende herstart."
