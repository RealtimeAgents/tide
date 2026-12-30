set -eu
url=https://github.com/Anil-matcha/open-skydive/releases/download/v0.1.4/OpenSkydive-macOS.dmg
sum=813f49702db4e09986a4bee267cd394c3de8304056574649a281d5ab3853a170
work=$(mktemp -d)
curl -fsSL -o "$work/openskydive.dmg" "$url"
echo "$sum  $work/openskydive.dmg" | shasum -a 256 -c -
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/openskydive.dmg"
ditto "$work/disk/OpenSkydive.app" /Applications/OpenSkydive.app
hdiutil detach -quiet "$work/disk"
rm -rf "$work"
codesign --verify --deep --strict /Applications/OpenSkydive.app
