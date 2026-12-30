set -eu
url=https://github.com/AryaBandhu/jiwa/releases/download/v0.9.5/Jiwa-0.9.5-mac-arm64.zip
sum=b1f9ecc1a47d40f2a6be77108e558785cc3bd2a2e4889e6e71baa6a0381cf170
work=$(mktemp -d)
curl -fsSL -o "$work/jiwa.zip" "$url"
echo "$sum  $work/jiwa.zip" | shasum -a 256 -c -
ditto -x -k "$work/jiwa.zip" /Applications
rm -rf "$work"
codesign --verify --deep --strict /Applications/Jiwa.app
