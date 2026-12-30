set -eu
url=https://github.com/lymvista/DeskDive/releases/download/v0.5.2/deskdive-x86_64-pc-windows-msvc.zip
sum=87f4403df4c82e10c890abe1c32ebd64fa3e3fb4b57b97002eb52a923bbed8b1
folder=~/AppData/Local/DeskDive/bin  # where its authors' installer puts it
work=$(mktemp -d)
curl -fsSL -o "$work/deskdive.zip" "$url"
echo "$sum  $work/deskdive.zip" | sha256sum -c -
mkdir -p "$folder"
/c/Windows/System32/tar.exe -xf "$work/deskdive.zip" -C "$folder" deskdive.exe
rm -rf "$work"
"$folder/deskdive.exe" --version
