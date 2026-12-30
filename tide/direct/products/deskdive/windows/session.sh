# session.sh: a session of DeskDive's, in place of the one that ended or paused: what a person would have
# in a terminal. Unattended: nobody is there to confirm what DeskDive calls high-impact steps.
# A program of Windows cannot read a pipe that Git's mkfifo makes. So the sentences are lines of a file,
# and tail reads them to the session. What goes on in the background must hold no output of the script's,
# or whoever called that would wait for its end.
set -eu
. ./paths.sh
folder=~/.config/deskdive
[ ! -f "$folder/session.pid" ] || kill "$(cat "$folder/session.pid")" 2>/dev/null || true
tail -n 0 -s 0.1 -f "$folder/input" 2>/dev/null |
  "$DESKDIVE" run --text-only --review-policy unattended >>"$LOGS/session.log" 2>&1 &
echo $! >"$folder/session.pid"
