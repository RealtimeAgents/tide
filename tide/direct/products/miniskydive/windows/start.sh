# What a person enters in MiniSkydive's settings, then the start.
set -eu
folder=~/AppData/Local/Programs/MiniSkydive
settings=~/AppData/Local/MiniSkydive
logs=/logs/agent/miniskydive
mkdir -p "$settings" "$logs"
# The application keeps its key in this file. Its calls go through tide. From "http://127.0.0.1" it concludes that
# the model is on this machine, and then keeps old pictures in the conversation that it leaves out for others. So
# that address gets a name.
echo '127.0.0.1 tide-model' >>/c/Windows/System32/drivers/etc/hosts
cat >"$settings/settings.json" <<END
{"url": "http://tide-model:${TIDE_MODEL_URL##*:}", "model": "$TIDE_MODEL", "token": "$OPENROUTER_API_KEY"}
END
# Its history, with a picture for each step, and its log go where they are kept with the trial.
rm -rf "$folder/runs"
MSYS_NO_PATHCONV=1 cmd.exe /c mklink /J "$(cygpath -w "$folder/runs")" "$(cygpath -w "$logs")"
# The way in for control.py, which its Python opens because of the second file.
cp door.py "$folder/.venv/Lib/site-packages/tide_door.py"
echo import tide_door >"$folder/.venv/Lib/site-packages/tide_door.pth"
"$folder/MiniSkydive.exe" </dev/null >/dev/null 2>&1 &
. ./paths.sh
exec "$TIDE_PYTHON" control.py ready
