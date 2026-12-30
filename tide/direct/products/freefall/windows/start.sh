# What a person writes in Freefall's settings file, then the start of its server, as the Start menu does.
set -eu
logs=$(cygpath -m /logs/agent/freefall)  # as programs of Windows write it
mkdir -p ~/.config/freefall "$logs"
cat >~/.config/freefall/config.toml <<END
provider = "openrouter:$TIDE_MODEL"
confirmations = false
log_sessions = true
runs_dir = "$logs"
END
# Its calls go through tide. For a model at 127.0.0.1 it has more patience than for one elsewhere, so that address
# gets a name. That this is http it wants to be told.
echo '127.0.0.1 tide-model' >>/c/Windows/System32/drivers/etc/hosts
FREEFALL_OPENROUTER_BASE_URL="http://tide-model:${TIDE_MODEL_URL##*:}" FREEFALL_ALLOW_CLEARTEXT_BASE_URL=1 \
  "/c/Program Files/Freefall/brain/python/python.exe" -I -B -m freefall.cli serve --only-named-hosted \
  </dev/null >"$logs/brain.log" 2>&1 &
exec "$TIDE_PYTHON" control.py ready
