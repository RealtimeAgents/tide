set -eu
url=https://github.com/saadkamal/opensky/releases/download/v0.9.19/Opensky-0.9.19-mac-arm64.zip
sum=55cdf4ffc18b35f690320c8aa7b28618d6e6b4794c35f2d6789cad67de16a220
work=$(mktemp -d)
curl -fsSL -o "$work/opensky.zip" "$url"
echo "$sum  $work/opensky.zip" | shasum -a 256 -c -
ditto -x -k "$work/opensky.zip" /Applications
rm -rf "$work"
codesign --verify --deep --strict /Applications/Opensky.app
