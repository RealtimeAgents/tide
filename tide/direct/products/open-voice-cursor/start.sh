# What a person does in Open Voice Cursor's setup and its settings, then the start.
#   provider, model   OpenRouter, and the model to test
#   voice             off: it is only typed to. Without an answer here its setup stands in the way
#   recordSessions    on: it writes down what it does, which tells control.js when a task has ended
set -eu
settings=~/.config/open-voice-cursor
library=~/Library/Logs/"Open Voice Cursor"
logs=/logs/agent/open-voice-cursor
mkdir -p "$settings" "$library" "$logs"
cat >"$settings/config.json" <<END
{
  "provider": "openrouter",
  "model": "$TIDE_MODEL",
  "voice": {"provider": "off"},
  "recordSessions": true
}
END
# Its recordings, with a picture for each request, go where they are kept with the trial.
ln -s "$logs" "$library/recordings"
# It takes the key from its environment when the keychain has none.
open -g -a "/Applications/Open Voice Cursor.app" --env OPENROUTER_API_KEY="$OPENROUTER_API_KEY"
exec osascript -l JavaScript control.js ready
