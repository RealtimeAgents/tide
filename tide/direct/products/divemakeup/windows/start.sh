# What a person does in Dive Makeup's first window and its settings, then the start. In config.json:
#   onboarding              the first window is done with
#   provider, planner, decision   what it fills in for an OpenRouter key and a chosen model
#   approval_tier           "Full Auto": it never asks before it acts. Made for virtual machines
#   consented_ai_providers  "Agree" to who receives the screen and the words: OpenRouter, the maker
#                           of the model, and whoever OpenRouter chooses for openrouter/free
set -eu
settings=~/AppData/Roaming/DiveMakeup
logs=/logs/agent/divemakeup
mkdir -p "$settings" "$logs"
sed "s|\$TIDE_MODEL|$TIDE_MODEL|g; s|\$maker|${TIDE_MODEL%%/*}|g" config.json >"$settings/config.json"
printf '{"schema_version": 1, "step": "complete", "completed": true}' >"$settings/onboarding.json"
. ./paths.sh
"$TIDE_PYTHON" control.py sign_in
# As on a Mac it may need another start: when the machine stands still, it stops watching for the user, and
# then it acts no more.
for attempt in 1 2 3; do
  ~/AppData/Local/Programs/DiveMakeup/dive-launcher.exe </dev/null >/dev/null 2>"$logs/app.log" &
  if "$TIDE_PYTHON" control.py ready; then exit 0; fi
  MSYS_NO_PATHCONV=1 taskkill.exe /F /T /IM dive-launcher.exe || true
  while ps -W | grep -qi 'dive-launcher'; do sleep 0.2; done
done
exit 1
