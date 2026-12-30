set -eu
url=https://github.com/Valen-Team/open-skydive/releases/download/v0.6.7/Open-Skydive-0.6.7-windows-x64.exe
sum=ea01563c1ca32ccc316853621d844c3efde6799a2c0b1cf08a8806edc0028cd0
work=$(mktemp -d)
curl -fsSL -o "$work/open-skydive.exe" "$url"
echo "$sum  $work/open-skydive.exe" | sha256sum -c -
# Without MSYS_NO_PATHCONV Git's bash would make a path of /S, which means: ask nothing.
MSYS_NO_PATHCONV=1 "$work/open-skydive.exe" /S
rm -rf "$work"
test -f ~/"AppData/Local/Programs/Open Skydive/Open Skydive.exe"
