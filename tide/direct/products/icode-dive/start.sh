# What a person does in iCode Dive's first window and its settings, then the start.
#   agentProvider, deepseek...  the preset for the model, with the address of tide's that stands for OpenRouter's
#   policy                      auto: it asks only before what it calls sensitive or destructive
#   onboardingComplete          the first window is done with
set -eu
settings="$HOME/Library/Application Support/icode-dive-desktop"
logs=/logs/agent/icode-dive
mkdir -p "$settings/data" "$logs/runs"
cat >"$settings/settings.json" <<END
{
  "agentProvider": "deepseek",
  "deepseekBaseUrl": "$TIDE_MODEL_URL",
  "deepseekModel": "$TIDE_MODEL",
  "policy": "auto",
  "onboardingComplete": true
}
END
# Its logs, and a journal of each session with the pictures, go where they are kept with the trial.
ln -s "$logs" "$settings/logs"
ln -s "$logs/runs" "$settings/data/runs"
chmod +x sidecar.sh
mkfifo /tmp/icode-dive.pipe
# The sidecar reads the key from the variable that ..._KEY_ENV names. The port is for control.js.
open -g -a "/Applications/iCode Dive.app" --env ICODE_DIVE_SIDECAR="$PWD/sidecar.sh" \
  --env ICODE_DIVE_DEEPSEEK_KEY_ENV=OPENROUTER_API_KEY --env OPENROUTER_API_KEY="$OPENROUTER_API_KEY" \
  --args --remote-debugging-port=9222
exec sh ./control.sh ready
