set -eu
url=https://github.com/walidboulanouar/freefall/releases/download/v0.4.0/Freefall-macOS.dmg
sum=6e0674909f2c698e92bc8d3563ace351c9b1e1f875da97dfa17dee6c0ec05586
work=$(mktemp -d)
curl -fsSL -o "$work/freefall.dmg" "$url"
echo "$sum  $work/freefall.dmg" | shasum -a 256 -c -
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/freefall.dmg"
ditto "$work/disk/Freefall.app" /Applications/Freefall.app
hdiutil detach -quiet "$work/disk"
rm -rf "$work"
codesign --verify --deep --strict /Applications/Freefall.app
