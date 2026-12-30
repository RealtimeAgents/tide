# What a person does in openSkydive's first window and its settings, then the start.
#   mcpEnabled   "Let other agents use openSkydive (MCP)": it opens the socket from which control.py
#                learns how a task goes
#   micOn        only when it is spoken to: its bar listens as soon as it is open
#   language     what the user speaks, then: its recogniser, macOS's own, has to be told
#   lastVersion  what it writes itself; without it a window opens to say that it was updated
set -eu
app=/Applications/openSkydive.app
settings="$HOME/Library/Application Support/dev.thinkflowlab.openskydive"
logs=/logs/agent/openskydive-thinkflow
mkdir -p "$settings" "$logs"
hears=false language=auto   # auto: that of the machine, English
if [ "$TIDE_INPUT" = speech ]; then
  hears=true
  case $TIDE_LANGUAGE in
    zh) language=zh-CN ;;
    ?*) language=$TIDE_LANGUAGE ;;
  esac
fi
cat >"$settings/settings.json" <<END
{
  "model": {"provider": "openrouter", "model": "$TIDE_MODEL"},
  "mcpEnabled": true,
  "micOn": $hears,
  "language": "$language",
  "lastVersion": "$(plutil -extract CFBundleShortVersionString raw $app/Contents/Info.plist)"
}
END
# Its own check: the permissions, whether there is a key, and whether all its parts load.
$app/Contents/MacOS/openskydive --doctor
# Whenever it starts its driver, that asks git about itself, for a log. On a Mac without Apple's developer
# tools this opens a window which offers to install them. So it finds a git here that fails, as the
# driver expects of one.
mkdir -p /tmp/no-git
ln -sf /usr/bin/false /tmp/no-git/git
# It takes a key from its environment, before the keychain. OPENSKYDIVE_GATEWAY_URL, "a gateway of yours", is
# the address it asks OpenRouter's models at, and changes nothing else.
open -g -a $app --stderr "$logs/app.log" --env OPENROUTER_API_KEY="$OPENROUTER_API_KEY" \
  --env OPENSKYDIVE_GATEWAY_URL="$TIDE_MODEL_URL" \
  --env OPENSKYDIVE_RUN_LOGS="$logs/runs" --env PATH="/tmp/no-git:$PATH"
"$TIDE_PYTHON" control.py ready
# Now and then its own look at its permissions fails at the start, though the check above found them all.
# Its setup window opens then and would stay in the middle of the screen.
osascript -l JavaScript bar.js tidy
if $hears; then
  osascript -l JavaScript bar.js rehearse
  nohup "$TIDE_PYTHON" control.py watch >"$logs/watch.log" 2>&1 </dev/null &
fi
