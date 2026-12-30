# What a person enters under Settings, API & Model, then the start.
set -eu
umask 077
app=ai.miniskydive.app
support="$HOME/Library/Application Support/Skydive-Agent"
logs=/logs/agent/miniskydive
mkdir -p "$support" "$logs"
# The application keeps its key in this file and not in the keychain.
printf '{"vision_llm_api_key":"%s"}' "$OPENROUTER_API_KEY" >"$support/credentials.json"
# From "http://127.0.0.1" it concludes that the model is on this machine, and then keeps old pictures in the
# conversation that it leaves out for others. 127.1 is the same address.
defaults write $app ms.saved.llmBaseURL "http://127.1:${TIDE_MODEL_URL##*:}"
defaults write $app ms.saved.llmModel "$TIDE_MODEL"
# Its history, with a picture for each step, and its log go where they are kept with the trial.
ln -s "$logs" "$support/runs"
open -g -a /Applications/MiniSkydive.app --env SKYDIVE_LOG_DIR="$logs"
# Its own Python has the accessibility interface; -B keeps it from writing into the signed bundle.
exec /Applications/MiniSkydive.app/Contents/Resources/backend/python/bin/python3 -B control.py ready
