set -eu
url=https://github.com/Valen-Team/open-skydive/releases/download/v0.6.7/Open-Skydive-0.6.7-mac-arm64.dmg
sum=59461e68544f4f85719d89f6d4ef09e5e28f459d951fbcd699b66c034ab8041a
app="/Applications/Open Skydive.app"
work=$(mktemp -d)
curl -fsSL -o "$work/open-skydive.dmg" "$url"
echo "$sum  $work/open-skydive.dmg" | shasum -a 256 -c -
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/open-skydive.dmg"
ditto "$work/disk/Open Skydive.app" "$app"
hdiutil detach -quiet "$work/disk"
rm -rf "$work"
codesign --verify --deep --strict "$app"
