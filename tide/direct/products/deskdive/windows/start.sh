# What a person writes in DeskDive's settings file, then the start of a session.
set -eu
. ./paths.sh
folder=~/.config/deskdive
mkdir -p "$folder" "$LOGS"
sed "s|\$TIDE_MODEL_URL|$TIDE_MODEL_URL|; s|\$TIDE_MODEL|$TIDE_MODEL|" deskdive.toml >"$folder/deskdive.toml"
printf '%s\n' "$OPENROUTER_API_KEY" | "$DESKDIVE" credential set openrouter --stdin
: >"$folder/input"
exec "$TIDE_PYTHON" control.py ready
