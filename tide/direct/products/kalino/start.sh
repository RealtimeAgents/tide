# What a person does in a terminal: name the model, give the key, start Kalino.
set -eu
mkdir -p /logs/agent/kalino
# Where Kalino keeps the APIs that a user adds to its own.
cat >~/.kalino/providers.json <<JSON
{"providers": {"openrouter": {"name": "OpenRouter", "base_url": "$TIDE_MODEL_URL"}}}
JSON
printf '%s' "$OPENROUTER_API_KEY" | ~/.local/bin/kalino login openrouter --model "$TIDE_MODEL"
mkfifo ~/.kalino/input
touch /logs/agent/kalino/terminal.log
session=session.plist
if [ "$TIDE_INPUT" = speech ]; then
  # With its microphone, which it has open all the time.
  session=spoken.plist
  sed 's/ --no-mic//' session.plist >$session
fi
launchctl bootstrap "gui/$(id -u)" $session
exec "$TIDE_PYTHON" control.py ready
