# session.sh: a session of DeskDive's, in place of the one that ended or paused: what a person would have
# in a terminal. Unattended: nobody is there to confirm what DeskDive calls high-impact steps.
# "<>" keeps the pipe it reads from open; with "<" it would end after the first sentence.
set -eu
folder=~/.config/deskdive
[ ! -f "$folder/session.pid" ] || kill "$(cat "$folder/session.pid")" 2>/dev/null || true
setsid /usr/local/bin/deskdive run --text-only --review-policy unattended \
    <>"$folder/input" >>/logs/agent/deskdive/session.log 2>&1 &
echo $! >"$folder/session.pid"
