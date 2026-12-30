set -eu
curl -fsSL -o chrome.dmg https://dl.google.com/chrome/mac/universal/stable/GGRO/googlechrome.dmg
hdiutil attach -nobrowse -quiet -mountpoint "$PWD/disk" chrome.dmg
# Without extended attributes, which the disk image adds and the signature does not allow.
sudo ditto --noextattr --norsrc "disk/Google Chrome.app" "/Applications/Google Chrome.app"
hdiutil detach -quiet "$PWD/disk"
codesign --verify --strict "/Applications/Google Chrome.app"
# Applications copied by a command are unknown to "open -a" until they are registered.
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister \
  -f "/Applications/Google Chrome.app"
defaults read "/Applications/Google Chrome.app/Contents/Info" CFBundleShortVersionString
