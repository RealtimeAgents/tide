# What a person does in Opensky's first window and its settings, then the start.
#   provider          the ChatGPT plan, which Opensky uses through the Codex CLI
#   onboarded         the first window is done with
#   reviewMode        it never asks before it clicks, types or sends
#   asksLess          that was the person's own choice, so no note about it opens
#   automaticUpdates  it stays the installed version
set -eu
settings="$HOME/Library/Application Support/Opensky"
mkdir -p "$settings"
cat >"$settings/preferences.json" <<END
{
  "provider": "chatgpt",
  "models": {"chatgpt": "$TIDE_MODEL"},
  "onboarded": true,
  "reviewMode": "never",
  "asksLess": true,
  "automaticUpdates": false
}
END
# The port is for control.js.
open -g -a /Applications/Opensky.app --args --remote-debugging-port=9222
exec sh ./control.sh ready
