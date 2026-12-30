# What a person does in OpenSkydive's first window, then the start. control.py connects the model.
#   onboardingDone            the first window is done with
#   whatsNewSeen              so is the one with its news, which would open instead
#   OPENSKYDIVE_TRACES_DIR    its record of each task, kept with the trial
#   OPENSKYDIVE_ACCOUNT_API   its authors' model service: an address where nothing answers
#   OPENSKYDIVE_UPDATE_FEED   the same for updates, whose notice would stay on the screen
#   OPENSKYDIVE_BASE_URL      where it asks the model. By 127.0.0.1 it would take it for a small local one,
#                             which it does not let draw; by 0.0.0.0, which is this Mac as well, it does not
set -eu
app=fun.brezza.openskydive.app
logs=/logs/agent/openskydive-mars
state=~/.local/state/openskydive
mkdir -p "$logs" "$state"
ln -s "$logs/openskydive.log" "$state/openskydive.log"
defaults write $app onboardingDone -bool true
defaults write $app whatsNewSeen -string 0.1.0@2026-12-16
if [ "$TIDE_INPUT" = speech ]; then
  # Under Settings, Voice. The model knows Chinese and English without being told which.
  defaults write $app speechEngine -string local:x-asr-zh-en
fi
open -g -a /Applications/OpenSkydive.app \
  --env OPENSKYDIVE_TRACES_DIR="$logs/traces" \
  --env OPENSKYDIVE_ACCOUNT_API=http://127.0.0.1:9 \
  --env OPENSKYDIVE_UPDATE_FEED=http://127.0.0.1:9 \
  --env OPENSKYDIVE_BASE_URL="http://0.0.0.0:${TIDE_MODEL_URL##*:}"
"$TIDE_PYTHON" control.py ready
if [ "$TIDE_INPUT" = speech ]; then
  # It would load the model when somebody starts to talk. This answers once it is there.
  curl -sS --fail-with-body -H "Content-Type: application/json" -d '{"id": "x-asr-zh-en"}' \
    http://127.0.0.1:18790/voice/models/load
fi
nohup "$TIDE_PYTHON" control.py confirm >"$logs/confirm.log" 2>&1 </dev/null &
