# What a person does in Opensky's first window and its settings, then the start.
#   provider          the ChatGPT plan, which Opensky uses through the Codex CLI
#   onboarded         the first window is done with
#   reviewMode        it never asks before it clicks, types or sends
#   asksLess          that was the person's own choice, so no note about it opens
#   automaticUpdates  it stays the installed version
#   autoListen        it does not listen whenever its bar opens; a Mac keeps it from that by giving it no
#                     microphone, which Windows does not ask about
set -eu
settings=~/AppData/Roaming/Opensky
mkdir -p "$settings"
cat >"$settings/preferences.json" <<END
{
  "provider": "chatgpt",
  "models": {"chatgpt": "$TIDE_MODEL"},
  "onboarded": true,
  "reviewMode": "never",
  "asksLess": true,
  "automaticUpdates": false,
  "autoListen": false
}
END
# The port is for control.js.
~/AppData/Local/Programs/opensky/Opensky.exe --remote-debugging-port=9222 </dev/null >/dev/null 2>&1 &
exec sh ./control.sh ready
