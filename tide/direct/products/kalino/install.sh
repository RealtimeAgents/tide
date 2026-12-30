set -eu
name=kalino-0.2.3-macos-arm64
sum=6752f9c69c3237b203866d3e31ce296ceeac0d40473244b0439bc39fe9b1d253
work=$(mktemp -d)
curl -fsSL -o "$work/$name.tar.xz" "https://github.com/anycua/kalino/releases/download/v0.2.3/$name.tar.xz"
echo "$sum  $name.tar.xz" >"$work/SHA256SUMS"
(cd "$work" && shasum -a 256 -c SHA256SUMS)
# Its own installer, which would fetch the newest release, gets this one.
tar -xJf "$work/$name.tar.xz" -C "$work" "$name/install.sh"
KALINO_FROM="$work" sh "$work/$name/install.sh"
~/.local/bin/kalino --version

# Its speech models, 1 GB, which it knows by revision and checksum. It fetches them when it is to hear for
# the first time: here as a recogniser for other programs, which says so once it has loaded them.
~/.local/bin/kalino hear >"$work/hear.log" 2>&1 &
hear=$!
until grep '^Speech recognition' "$work/hear.log"; do
  kill -0 $hear || { cat "$work/hear.log"; exit 1; }
  sleep 1
done
kill $hear
rm -rf "$work"
