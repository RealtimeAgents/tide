set -eu
url=https://github.com/lymvista/DeskDive/releases/download/v0.5.2/deskdive-aarch64-apple-darwin.tar.gz
sum=39b7b4b2f4fc6ee54da388e56c8c6b6402d407b6d9d515e7a324ca4485aea660
work=$(mktemp -d)
curl -fsSL -o "$work/deskdive.tar.gz" "$url"
echo "$sum  $work/deskdive.tar.gz" | shasum -a 256 -c -
tar -xzf "$work/deskdive.tar.gz" -C "$work"
sudo mkdir -p /usr/local/bin
sudo install -m 755 "$work/deskdive" /usr/local/bin/deskdive
rm -rf "$work"
/usr/local/bin/deskdive --version
