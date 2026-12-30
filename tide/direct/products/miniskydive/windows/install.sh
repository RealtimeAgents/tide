set -eu
url=https://github.com/MiG-NJU/MiniSkydive/releases/download/v0.2.0/MiniSkydive-Windows-x64.zip
sum=55c75459242c995313ba60e6798a6b6deb5df68393f078e9d32ddb27ccde1cc0
folder=~/AppData/Local/Programs/MiniSkydive  # where its installer, which would also start it, puts it
work=$(mktemp -d)
curl -fsSL -o "$work/miniskydive.zip" "$url"
echo "$sum  $work/miniskydive.zip" | sha256sum -c -
mkdir -p "$folder"
/c/Windows/System32/tar.exe -xf "$work/miniskydive.zip" -C "$folder" --strip-components 1
rm -rf "$work"
# What it does at its first start: it fetches a Python and the libraries, today's versions of them.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(cygpath -w "$folder/runtime/bootstrap.ps1")"
"$folder/.venv/Scripts/python.exe" -c 'import onnxruntime, sherpa_onnx, sounddevice, tkinter'
