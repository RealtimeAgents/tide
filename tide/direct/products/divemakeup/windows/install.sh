set -eu
url=https://github.com/web-casa/divemakeup/releases/download/v0.10.2/DiveMakeup-0.10.2-windows-amd64-portable.zip
sum=6596503ed03e82c318fea4436f06ab7257220d3c64d19e9402d9881ec4494c56
folder=~/AppData/Local/Programs/DiveMakeup
work=$(mktemp -d)
curl -fsSL -o "$work/divemakeup.zip" "$url"
echo "$sum  $work/divemakeup.zip" | sha256sum -c -
mkdir -p "$folder"
/c/Windows/System32/tar.exe -xf "$work/divemakeup.zip" -C "$folder" --strip-components 1
rm -rf "$work"
"$folder/dive-launcher.exe" --version
