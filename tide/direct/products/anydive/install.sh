set -eu
# Its authors have published pre-releases only; this is the newest for macOS.
url=https://github.com/jd-opensource/AnyDive/releases/download/macos-v0.1.0-preview.6/AnyDive-mac-arm64.dmg
sum=8c5348dc84673a15bf59f115e89be648689f016f42f2691362d71a7d8fdb501b
work=$(mktemp -d)
curl -fsSL -o "$work/anydive.dmg" "$url"
echo "$sum  $work/anydive.dmg" | shasum -a 256 -c -
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/anydive.dmg"
ditto "$work/disk/AnyDive.app" /Applications/AnyDive.app
hdiutil detach -quiet "$work/disk"
rm -rf "$work"
codesign --verify --deep --strict /Applications/AnyDive.app
