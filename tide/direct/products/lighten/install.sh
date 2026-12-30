set -eu
url=https://github.com/RealtimeAgents/lighten/releases/download/v0.1.0/Lighten-0.1.0-Apple.silicon.dmg
# The release publishes no checksum; this one is of the file as downloaded.
sum=d84482c94cbfda363a0c784dc422e3549d3c77fe74e69f45f40bbf4bf1893133
work=$(mktemp -d)
curl -fsSL -o "$work/lighten.dmg" "$url"
echo "$sum  $work/lighten.dmg" | shasum -a 256 -c -
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/lighten.dmg"
ditto "$work/disk/Lighten.app" /Applications/Lighten.app
hdiutil detach -quiet "$work/disk"
rm -rf "$work"
codesign --verify --deep --strict /Applications/Lighten.app

# The speech model configure.py names, where the application would download it to itself; the
# checksum is the one its catalogue has.
url=https://huggingface.co/handy-computer/Qwen3-ASR-0.6B-gguf/resolve/e4e16599b900eb0cb36e524514756bb92eb092b7/Qwen3-ASR-0.6B-Q8_0.gguf
sum=f081b2d5e23bd669d92cc331d722a8a0681943b8e6f34b48996fd5c319b5acd8
models=~/Library/Application\ Support/Lighten/data/models
mkdir -p "$models"
curl -fsSL -o "$models/${url##*/}" "$url"
echo "$sum  $models/${url##*/}" | shasum -a 256 -c -
