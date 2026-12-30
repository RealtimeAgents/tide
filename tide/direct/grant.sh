#!/bin/bash
# grant.sh "SERVICE..." APP...: give applications macOS permissions without a click. An application is
# a bundle or a bare executable; macOS knows the one by its identifier, the other by its path. The
# service kTCCServiceAppleEvents stands for scripting System Events, which moves windows, and the
# applications of macOS that hold what a desktop begins with. Runs in the guest, a virtual machine made for tests,
# where System Integrity Protection is off:
# - a permission counts only while the application meets the requirement stored with it, so that is
#   taken from what is installed; an unsigned rebuild needs this again;
# - macOS asks again from time to time whether a program may see the screen, unless the date of the
#   next question lies far ahead. It lists an application that lies outside the usual folders by its
#   address there, and not by its identifier.
set -euo pipefail
services=$1; shift
system="/Library/Application Support/com.apple.TCC/TCC.db"
user="$HOME/Library/Application Support/com.apple.TCC/TCC.db"
csrutil status | grep -q 'disabled' || { echo "System Integrity Protection is on in this image" >&2; exit 1; }
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT

requirement() {
  codesign -d -r- "$1" 2>/dev/null | sed -n 's/^#* *designated => //p' >"$work/text"
  csreq -r "$work/text" -b "$work/blob" && xxd -p "$work/blob" | tr -d '\n'
}

# macOS writes to these, too; wait for it.
tcc() { sudo sqlite3 -cmd ".timeout 20000" "$@"; }

names=()
for app in "$@"; do
  if [ -d "$app" ]; then
    type=0 id=$(plutil -extract CFBundleIdentifier raw "$app/Contents/Info.plist")
    names+=("file://$app/")
  else
    type=1 id=$app
  fi
  names+=("$id")
  blob=$(requirement "$app")
  for service in $services; do
    base=$system scripted=UNUSED
    case $service in
      kTCCServiceMicrophone|kTCCServiceSpeechRecognition|kTCCServiceCalendar|kTCCServiceReminders|kTCCServiceAddressBook|kTCCServiceSystemPolicy*Folder) base=$user ;;
      kTCCServiceAppleEvents) base=$user scripted="com.apple.systemevents com.apple.TextEdit com.apple.Notes com.apple.iCal com.apple.finder com.apple.mail com.apple.reminders com.apple.Safari com.google.Chrome com.apple.Preview com.apple.AddressBook com.apple.Music com.apple.QuickTimePlayerX com.apple.ScriptEditor2 com.apple.Automator com.apple.Terminal com.apple.systempreferences" ;;
    esac
    for other in $scripted; do
      tcc "$base" "INSERT OR REPLACE INTO access
        (service,client,client_type,auth_value,auth_reason,auth_version,csreq,indirect_object_identifier_type,indirect_object_identifier,flags)
        VALUES ('$service','$id',$type,2,2,1,X'$blob',0,'$other',0);"
    done
    [ "$(tcc "$base" "SELECT count(*) FROM access WHERE service='$service' AND client='$id' AND auth_value=2;")" -ge 1 ]
  done
done

/opt/tide/python/bin/python3 - "${names[@]}" <<'END'
import datetime, os, pathlib, plistlib, sys, urllib.parse

file = pathlib.Path.home() / "Library/Group Containers/group.com.apple.replayd/ScreenCaptureApprovals.plist"
file.parent.mkdir(parents=True, exist_ok=True)
approvals = plistlib.loads(file.read_bytes()) if file.exists() else {}
now = datetime.datetime.now(datetime.UTC).replace(tzinfo=None, microsecond=0)
for name in sys.argv[1:]:
    approvals[urllib.parse.quote(name, safe="/:") if name.startswith("file:") else name] = {
        "kScreenCaptureApprovalLastAlerted": now,
        "kScreenCaptureApprovalLastUsed": now,
        "kScreenCapturePrivacyHintDate": now + datetime.timedelta(days=50 * 365),
        "kScreenCapturePrivacyHintPolicy": 50 * 365 * 24 * 3600,
        "kScreenCaptureAlertableUsageCount": 0,
    }
file.write_bytes(plistlib.dumps(approvals, fmt=plistlib.FMT_BINARY))
os.chmod(file, 0o600)
END
