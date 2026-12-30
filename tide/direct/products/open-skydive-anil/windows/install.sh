set -eu
url=https://github.com/Anil-matcha/open-skydive/releases/download/v0.1.4/OpenSkydive-windows-x64.msi
sum=2dc937f95d9ef5235cb7cb3177a61f8c4ae44c26d4eab8f4398a88721b970c1b
work=$(mktemp -d)
curl -fsSL -o "$work/openskydive.msi" "$url"
echo "$sum  $work/openskydive.msi" | sha256sum -c -
# Without MSYS_NO_PATHCONV Git's bash would make paths of these switches.
MSYS_NO_PATHCONV=1 msiexec.exe /i "$(cygpath -w "$work/openskydive.msi")" /qn /norestart
rm -rf "$work"
test -f "/c/Program Files/OpenSkydive/bin/openskydive-windows.exe"
