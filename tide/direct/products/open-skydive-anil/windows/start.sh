# What a person writes in the application's settings file, then the start of its server, as its window
# does.
set -eu
logs=$(cygpath -m /logs/agent/open-skydive-anil)  # as programs of Windows write it
case $TIDE_ACCOUNT in
  codex) vendor=chatgpt ;;
  openrouter) vendor=openrouter && export OPENSKYDIVE_OPENROUTER_BASE_URL="$TIDE_MODEL_URL" ;;  # through tide
esac
mkdir -p ~/.config/openskydive "$logs"
cat >~/.config/openskydive/config.toml <<END
provider = "$vendor:$TIDE_MODEL"
confirmations = false
log_sessions = true
runs_dir = "$logs"
END
"/c/Program Files/OpenSkydive/brain/python/python.exe" -I -B -m openskydive.cli serve --host 127.0.0.1 \
  </dev/null >"$logs/brain.log" 2>&1 &
exec "$TIDE_PYTHON" control.py ready
