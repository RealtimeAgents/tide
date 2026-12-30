# What a person writes in DeskDive's settings file, then the start of a session.
set -eu
folder=~/.config/deskdive
mkdir -p "$folder" /logs/agent/deskdive
sed "s|\$TIDE_MODEL_URL|$TIDE_MODEL_URL|; s|\$TIDE_MODEL|$TIDE_MODEL|" deskdive.toml >"$folder/deskdive.toml"
printf '%s\n' "$OPENROUTER_API_KEY" | /usr/local/bin/deskdive credential set openrouter --stdin
mkfifo "$folder/input"
exec "$TIDE_PYTHON" control.py ready
