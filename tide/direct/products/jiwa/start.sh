# What a person does in Jiwa's window, under Connections, then the start.
#   provider, models    the ChatGPT plan, which Jiwa uses through the Codex CLI, or OpenRouter
#   automaticUpdates    it does not look for a newer version
set -eu
case $TIDE_ACCOUNT in
  codex) provider=chatgpt ;;
  # It takes the key from its environment, too, and that before one saved in its window.
  openrouter) provider=openrouter; set -- --env "OPENROUTER_API_KEY=$OPENROUTER_API_KEY" ;;
esac
settings="$HOME/Library/Application Support/Jiwa"
logs=/logs/agent/jiwa
mkdir -p "$settings" "$logs"
cat >"$settings/preferences.json" <<END
{
  "provider": "$provider",
  "models": {"$provider": "$TIDE_MODEL"},
  "automaticUpdates": false
}
END
# --login is what it gets when it starts with the Mac; the port is for control.js.
open -g -a /Applications/Jiwa.app --stdout "$logs/actions.log" --stderr "$logs/errors.log" "$@" \
  --args --login --remote-debugging-port=9222
exec sh ./control.sh ready
