set -eu
url=https://github.com/saadkamal/opensky/releases/download/v0.9.19/Opensky-0.9.19-win-x64-Setup.exe
sum=97e2931faa93ecea666e90bb0baa80aeaf21a8ebd7bc770310da8444c39f7919
work=$(mktemp -d)
curl -fsSL -o "$work/opensky.exe" "$url"
echo "$sum  $work/opensky.exe" | sha256sum -c -
# Without MSYS_NO_PATHCONV Git's bash would make a path of /S, which means: ask nothing.
MSYS_NO_PATHCONV=1 "$work/opensky.exe" /S
rm -rf "$work"
test -f ~/AppData/Local/Programs/opensky/Opensky.exe
