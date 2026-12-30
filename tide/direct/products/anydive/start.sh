# What a person does in AnyDive's first window and its settings, then the start.
#   provider   the ChatGPT plan, which AnyDive uses through the Codex CLI
#   onboarded  the first window is done with
#   dryRun     off: it uses the mouse and the keyboard, instead of showing what it would do
set -eu
settings="$HOME/Library/Application Support/AnyDive"
mkdir -p "$settings"
cat >"$settings/preferences.json" <<END
{
  "provider": "chatgpt",
  "models": {"chatgpt": "$TIDE_MODEL"},
  "onboarded": true,
  "dryRun": false
}
END
# The port is for control.js.
open -g -a /Applications/AnyDive.app --args --remote-debugging-port=9222
exec sh ./control.sh ready
