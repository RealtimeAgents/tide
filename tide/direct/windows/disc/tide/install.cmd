@echo off
rem Runs from Microsoft's disk (../autounattend.xml): puts Windows on the empty hard disk, with tide's settings
rem in its registry before it has ever run, and switches the machine off. Setup's checks, such as for a TPM,
rem are its own and do not come.
set here=%~dp0
for %%d in (C D E F G H) do if exist %%d:\sources\install.wim set image=%%d:\sources\install.wim
(
echo select disk 0
echo clean
echo convert gpt
echo create partition efi size=260
echo format quick fs=fat32
echo assign letter=S
echo create partition msr size=16
echo create partition primary
echo format quick fs=ntfs label=Windows
echo assign letter=W
) >X:\disk.txt
diskpart /s X:\disk.txt || goto failed
dism /Apply-Image /ImageFile:%image% /Index:1 /ApplyDir:W:\ || goto failed
W:\Windows\System32\bcdboot W:\Windows /s S: /f UEFI || goto failed
xcopy %here%unattend.xml W:\Windows\Panther\ /y || goto failed
xcopy %here%* W:\tide\ /e /y || goto failed
rem At its first start Windows asks here whether an organisation has registered this machine, and takes its rules.
for %%n in (ztd cs) do echo 0.0.0.0 %%n.dds.microsoft.com>>W:\Windows\System32\drivers\etc\hosts
reg load HKLM\tide-SYSTEM W:\Windows\System32\config\SYSTEM || goto failed
reg load HKLM\tide-SOFTWARE W:\Windows\System32\config\SOFTWARE || goto failed
reg load HKLM\tide-USER W:\Users\Default\NTUSER.DAT || goto failed
reg import %here%settings.reg || goto failed
for %%h in (SYSTEM SOFTWARE USER) do reg unload HKLM\tide-%%h || goto failed
wpeutil shutdown
exit
:failed
echo Windows was not installed: see above.
pause
