# Runs once, when the user of a new Windows is signed in for the first time (unattend.xml). When it is done, the
# machine takes commands over SSH, and image.py goes on from there.
$ErrorActionPreference = 'Stop'
Start-Transcript C:\tide\first.log

# Never asleep. The firewall would ask about a product that listens; the machine is behind QEMU's network.
powercfg /change standby-timeout-ac 0
powercfg /change monitor-timeout-ac 0
Set-NetFirewallProfile -All -Enabled False

# Git for Windows has the bash that scripts run in, and all of an SSH server's libraries but not the server.
$git = Start-Process -Wait -PassThru C:\tide\git.exe '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-'
if ($git.ExitCode) { throw "Git was not installed: $($git.ExitCode)" }
Copy-Item -Recurse -Force C:\tide\sshd\* 'C:\Program Files\Git'

# The server starts at each sign-in as the user's own program, in the session of the desktop, with all of an
# administrator's rights. A service would have a session of its own, and what it starts would not be seen.
# Without a priority of its own a task gets less of the processors than what the user starts.
$start = New-ScheduledTaskAction -Execute conhost.exe -Argument '--headless "C:\Program Files\Git\bin\bash.exe" --login C:/tide/sshd.sh'
$sign_in = New-ScheduledTaskTrigger -AtLogOn -User user
$as = New-ScheduledTaskPrincipal -UserId user -LogonType Interactive -RunLevel Highest
$how = New-ScheduledTaskSettingsSet -Priority 4 -ExecutionTimeLimit 0 -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName tide -Action $start -Trigger $sign_in -Principal $as -Settings $how
Start-ScheduledTask tide
Remove-Item -Recurse C:\tide\git.exe, C:\tide\sshd, C:\tide\install.cmd, C:\tide\settings.reg
