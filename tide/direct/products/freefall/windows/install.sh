set -eu
url=https://github.com/walidboulanouar/freefall/releases/download/v0.4.0/Freefall-windows-x64.msi
sum=39972f71f2ed870af9b9c4f12fdcd9abbec37e97490f968da7843c863069cb99
work=$(mktemp -d)
curl -fsSL -o "$work/freefall.msi" "$url"
echo "$sum  $work/freefall.msi" | sha256sum -c -
# /qn: ask nothing. Without MSYS_NO_PATHCONV Git's bash would make a path of it.
MSYS_NO_PATHCONV=1 msiexec.exe /i "$(cygpath -w "$work/freefall.msi")" /qn /norestart
rm -rf "$work"
test -f "/c/Program Files/Freefall/bin/freefall-windows.exe"
