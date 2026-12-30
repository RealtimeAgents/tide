set -eu
url=https://github.com/castor639/airglide/releases/download/v0.2.3/Airglide-Mac.dmg
sum=eed6598b2cd850db87440298543ed8cdd6467a638c7dbb8557f54a2878b96339
work=$(mktemp -d)
curl -fsSL -o "$work/airglide.dmg" "$url"
echo "$sum  $work/airglide.dmg" | shasum -a 256 -c -
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/airglide.dmg"
ditto "$work/disk/Airglide.app" /Applications/Airglide.app
hdiutil detach -quiet "$work/disk"
rm -rf "$work"
codesign --verify --deep --strict /Applications/Airglide.app

# It hears with macOS's own recogniser, and only where that works on the Mac itself. macOS has what this
# needs for English; for Chinese it fetches 1 GB of its own. Its recogniser wants Dictation to be on.
defaults write com.apple.assistant.support "Dictation Enabled" -bool true
"$TIDE_PYTHON" recogniser.py en-US zh-CN
