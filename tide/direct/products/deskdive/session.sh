# session.sh: a session of DeskDive's, in place of the one that ended or paused.
set -eu
me=gui/$(id -u)
launchctl print "$me/deskdive" >/dev/null 2>&1 || launchctl bootstrap "$me" session.plist
launchctl kickstart -k "$me/deskdive"
