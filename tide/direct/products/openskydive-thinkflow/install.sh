set -eu
url=https://github.com/ThinkFlowLab/openSkydive/releases/download/v0.3.4/openSkydive-macOS.dmg
sum=c295526899099339060c34fa5f6d7f0a1bf4c6f4f695adf64ef5b3624bacb70b
work=$(mktemp -d)
curl -fsSL -o "$work/openskydive.dmg" "$url"
echo "$sum  $work/openskydive.dmg" | shasum -a 256 -c -
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/openskydive.dmg"
ditto "$work/disk/openSkydive.app" /Applications/openSkydive.app
hdiutil detach -quiet "$work/disk"
rm -rf "$work"
codesign --verify --strict /Applications/openSkydive.app
# Its setup check puts the helper that product.yaml names in its place. That a key is missing is no news.
/Applications/openSkydive.app/Contents/MacOS/openskydive --doctor || true

# It hears with macOS's own recogniser, and only where that works on the Mac itself. macOS has what this
# needs for English; for Chinese it fetches 1 GB of its own. Its recogniser wants Dictation to be on.
defaults write com.apple.assistant.support "Dictation Enabled" -bool true
"$TIDE_PYTHON" recogniser.py en-US zh-CN
