set -eu
release=https://github.com/icodehq/icode-dive/releases/download/v0.5.19
work=$(mktemp -d)
fetch() {
  curl -fsSL -o "$work/$1.zip" "$release/iCode-Dive-0.5.19-mac-$1.zip"
  echo "$2  $work/$1.zip" | shasum -a 256 -c -
}
fetch arm64 e7f0d13ffd96c5708098bdc77336d81eca79a3b07c80a42fed02da803147121e
ditto -x -k "$work/arm64.zip" /Applications
# The sidecar in there ends at once with "macOS bridge requires cgo". The one for Intel is whole.
fetch x64 6cc43f9304857a56c10569ce584ea33ef713711e0b0f5ba689b79c79bf6245aa
ditto -x -k "$work/x64.zip" "$work/x64"
sudo softwareupdate --install-rosetta --agree-to-license
sudo mkdir -p /usr/local/bin
sudo install -m 755 "$work/x64/iCode Dive.app/Contents/Resources/sidecar/icode-dive-sidecar" /usr/local/bin
rm -rf "$work"
# It runs. The application has no signature that could be verified.
/usr/local/bin/icode-dive-sidecar -h 2>&1 | grep "desktop bridge"
