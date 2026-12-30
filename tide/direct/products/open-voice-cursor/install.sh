set -eu
url=https://github.com/voice-cursor/open-voice-cursor/releases/download/v0.2.1/Open-Voice-Cursor-0.2.1.dmg
sum=239292405775fb25f20daedcbf9e0269b1a80590b991fde9ad42422dd681ba60
app="Open Voice Cursor.app"
work=$(mktemp -d)
curl -fsSL -o "$work/cursor.dmg" "$url"
echo "$sum  $work/cursor.dmg" | shasum -a 256 -c -
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/cursor.dmg"
ditto "$work/disk/$app" "/Applications/$app"
hdiutil detach -quiet "$work/disk"
rm -rf "$work"
codesign --verify --deep --strict "/Applications/$app"
