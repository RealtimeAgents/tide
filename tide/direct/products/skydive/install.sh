# The ChatGPT application, unless the machine has this version already, and Skydive out of it, at the place
# where ChatGPT looks for it: the permissions are given to that one.
set -eu
version=26.1218.51550
sum=c8dac12ed4fc2bfb8cb8c4cffde6069229f1a1e70ec3d6f550afd621dc13299b
app=/Applications/ChatGPT.app
if [ "$(plutil -extract CFBundleShortVersionString raw $app/Contents/Info.plist 2>/dev/null)" != $version ]; then
  work=$(mktemp -d)
  curl -fsSL -o "$work/app.zip" https://persistent.oaistatic.com/codex-app-prod/ChatGPT-darwin-arm64-$version.zip
  echo "$sum  $work/app.zip" | shasum -a 256 -c -
  sudo rm -rf $app
  sudo ditto -x -k "$work/app.zip" /Applications
  rm -rf "$work"
fi
codesign --verify --strict $app
mkdir -p ~/.codex/skydive
ditto $app/Contents/Resources/Skydive.app ~/.codex/skydive/Skydive.app
codesign --verify --deep --strict ~/.codex/skydive/Skydive.app
# It stays at this version.
defaults write com.openai.codex SUEnableAutomaticChecks -bool false
defaults write com.openai.codex SUAutomaticallyUpdate -bool false
