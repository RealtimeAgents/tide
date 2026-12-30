# What a person does in the first windows of ChatGPT and of Skydive, then the start. ChatGPT is signed in at
# ~/.codex and opens Skydive together with itself.
set -eu
[ "$TIDE_MODEL" = sd-fast ] || { echo "Skydive lets nobody choose its model"; exit 1; }
cp state.json ~/.codex/.codex-global-state.json   # ChatGPT's welcome pages are done with
defaults write com.openai.sky.dive skydive.onboardingStep complete   # and Skydive's
open -g -a /Applications/ChatGPT.app
osascript -l JavaScript control.js ready
mkdir -p /logs/agent/skydive
nohup osascript -l JavaScript control.js confirm >/logs/agent/skydive/confirm.log 2>&1 </dev/null &
if [ "$TIDE_INPUT" = speech ]; then osascript -l JavaScript control.js listen; fi
