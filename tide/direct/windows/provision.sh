# Sets a new Windows up, over SSH: what tide and many products need there, and Chrome. image.py writes RUNTIME,
# PYTHON, FFMPEG, CODEX and CHROME before it, each an address and a SHA-256, and CHROME_SWITCHES.
set -e
mkdir -p /c/tide/setup /c/tide/bin /c/tide/logs ~/.local
cd /c/tide/setup
fetch() { curl -fsSL --retry 3 -o "$3" "$1"; echo "$2  $3" | sha256sum -c - >/dev/null; }

# Harbor's folder at the root.
echo 'C:/tide/logs /logs ntfs binary,posix=0,noacl,user 0 0' >>/etc/fstab

fetch "${RUNTIME[@]}" runtime.exe
# Without this Git's bash would make paths of the switches.
MSYS_NO_PATHCONV=1 ./runtime.exe /install /quiet /norestart
fetch "${PYTHON[@]}" python.tgz
tar -C /c/tide -xzf python.tgz
fetch "${FFMPEG[@]}" ffmpeg.gz
gunzip -c ffmpeg.gz >/c/tide/bin/ffmpeg.exe
# The Codex CLI, for products that work on a ChatGPT plan; signed in only while an episode runs.
fetch "${CODEX[@]}" codex.tgz
tar -C ~/.local -xzf codex.tgz
~/.local/bin/codex.exe --version >/dev/null

fetch "${CHROME[@]}" chrome.exe
./chrome.exe --do-not-launch-chrome --system-level
test -x '/c/Program Files/Google/Chrome/Application/chrome.exe'
# Whoever starts Chrome from the Start menu or the desktop gets one that tide can read.
cat >entries.ps1 <<EOF
\$shell = New-Object -ComObject WScript.Shell
\$menu = "\$env:ProgramData\\Microsoft\\Windows\\Start Menu\\Programs"
Get-Item "\$menu\\Google Chrome.lnk", "\$env:PUBLIC\\Desktop\\Google Chrome.lnk" | ForEach-Object {
    \$entry = \$shell.CreateShortcut(\$_.FullName)
    \$entry.Arguments = '$CHROME_SWITCHES'
    \$entry.Save()
}
EOF
powershell -NoProfile -ExecutionPolicy Bypass -File entries.ps1

# Notepad is the classic one, which a document can be given to. Where the Store's is, Windows starts that in its
# place, also for a .txt, for which the classic one is then no longer named.
cat >notepad.ps1 <<'EOF'
$ErrorActionPreference = 'Stop'
Get-AppxPackage Microsoft.WindowsNotepad | Remove-AppxPackage
Get-AppxProvisionedPackage -Online | Where-Object DisplayName -eq Microsoft.WindowsNotepad |
    Remove-AppxProvisionedPackage -Online | Out-Null
$program = "$env:windir\System32\notepad.exe"
$shell = New-Object -ComObject WScript.Shell
$entry = $shell.CreateShortcut("$env:ProgramData\Microsoft\Windows\Start Menu\Programs\Accessories\Notepad.lnk")
$entry.TargetPath = $program
$entry.Save()
New-Item -Force HKLM:\SOFTWARE\Classes\txtfilelegacy\shell\open\command -Value "$program %1" | Out-Null
# It would offer the Store's in a line above the text.
$own = New-Item -Force HKCU:\Software\Microsoft\Notepad
$own | New-ItemProperty -Name ShowStoreBanner -Value 0 -PropertyType DWord | Out-Null
EOF
powershell -NoProfile -ExecutionPolicy Bypass -File notepad.ps1

# For tide's question whether Chrome runs (tasks/chrome.py): pgrep -x 'NAME|NAME', of Windows' own programs.
mkdir -p /usr/local/bin
cat >/usr/local/bin/pgrep <<'EOF'
#!/bin/sh
ps -W | grep -iE "[\\/]($2)[.]exe\$" | awk '{ print $4 }' | grep .
EOF

cd /
rm -r /c/tide/setup
