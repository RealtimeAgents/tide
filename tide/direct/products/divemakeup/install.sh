set -eu
url=https://github.com/web-casa/divemakeup/releases/download/v0.10.2/DiveMakeup-0.10.2-darwin-arm64.dmg
sum=c27948a2a88b8aa5c7f287f089551ff1b197a06e7e0312818c0b384f43e6f9c6
work=$(mktemp -d)
curl -fsSL -o "$work/divemakeup.dmg" "$url"
echo "$sum  $work/divemakeup.dmg" | shasum -a 256 -c -
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/divemakeup.dmg"
ditto "$work/disk/DiveMakeup.app" /Applications/DiveMakeup.app
hdiutil detach -quiet "$work/disk"
rm -rf "$work"
codesign --verify --deep --strict /Applications/DiveMakeup.app
