set -eu
url=https://github.com/MiG-NJU/MiniSkydive/releases/download/v0.2.0/MiniSkydive-macOS-arm64.dmg
sum=f439c45f09e52e164a5b05ca1e6eeffb4379b6d32061ff95d554b2313fce4b1b
work=$(mktemp -d)
curl -fsSL -o "$work/miniskydive.dmg" "$url"
echo "$sum  $work/miniskydive.dmg" | shasum -a 256 -c -
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/miniskydive.dmg"
ditto "$work/disk/MiniSkydive.app" /Applications/MiniSkydive.app
hdiutil detach -quiet "$work/disk"
rm -rf "$work"
codesign --verify --deep --strict /Applications/MiniSkydive.app
