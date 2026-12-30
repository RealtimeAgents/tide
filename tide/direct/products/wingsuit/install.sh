set -eu
url=https://github.com/loperdev/wingsuit/releases/download/v0.1.4/Wingsuit.dmg
sum=35c36895f481c5578bba2a66a67d15a59fd65bda141b892eac509aea98eaac87
work=$(mktemp -d)
curl -fsSL -o "$work/wingsuit.dmg" "$url"
echo "$sum  $work/wingsuit.dmg" | shasum -a 256 -c -
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/wingsuit.dmg"
ditto "$work/disk/Wingsuit.app" /Applications/Wingsuit.app
hdiutil detach -quiet "$work/disk"
rm -rf "$work"
codesign --verify --deep --strict /Applications/Wingsuit.app

# It hears with macOS's own recogniser, set to British English, and that sends the sound to Apple unless
# macOS has the language on the machine. macOS brings American English alone and fetches this one itself.
# Its recogniser wants Dictation to be on.
defaults write com.apple.assistant.support "Dictation Enabled" -bool true
"$TIDE_PYTHON" recogniser.py en-GB
