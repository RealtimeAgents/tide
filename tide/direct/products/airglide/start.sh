# What a person does in Airglide's settings, then the start. Its launch options choose the model for one
# run, and the key they read from a file stays in memory: no keychain, and no first window.
#   --provider openai         its name for every server with OpenAI's chat completions
#   --screen                  "Use screen context": the model gets a picture of the screen with each step
#   --actions                 "Allow desktop actions"
#   automaticDesktopActions   "Run desktop actions without asking each time"
#   --timings, --request-report   it writes what becomes of each sentence, and the time and tokens it takes
set -eu
app=/Applications/Airglide.app
logs=/logs/agent/airglide
mkdir -p "$logs"
key=$(mktemp)
printf %s "$OPENROUTER_API_KEY" >"$key"
defaults write io.github.castor639.airglide automaticDesktopActions -bool true
set -- --provider openai --endpoint "$TIDE_MODEL_URL/chat/completions" \
  --model "$TIDE_MODEL" --key-file "$key" --screen --actions
# Its own check, which ends by itself.
check() { open -g -W -a "$app" --stdout "$logs/setup.log" --args --check-setup "$@"; }
says() { grep -qx "$1" "$logs/setup.log"; }
check "$@"
for line in "Accessibility: Enabled" "Screen Recording: Enabled"; do
  says "$line" || { cat "$logs/setup.log"; exit 1; }
done
if [ "$TIDE_INPUT" = speech ]; then
  # It tries the recogniser for three seconds, which may be too short for one that is not loaded yet.
  for attempt in 1 2 3 4 5; do says "Dictation: on" || check "$@"; done
  for line in "Microphone: Enabled" "Speech Recognition: Enabled" "Dictation: on"; do
    says "$line" || { cat "$logs/setup.log"; exit 1; }
  done
fi
open -g -a "$app" --stderr "$logs/airglide.log" --args "$@" --timings --request-report
osascript -l JavaScript control.js ready
rm "$key"
if [ "$TIDE_INPUT" = speech ]; then
  # It expects the language of the machine, English, until it is told another.
  [ "$TIDE_LANGUAGE" != zh ] || osascript -l JavaScript control.js chinese
  osascript -l JavaScript control.js listen
  # What it asks while it works, run.sh passes on to the user for typed sentences only.
  nohup osascript -l JavaScript control.js watch >"$logs/watch.log" 2>&1 </dev/null &
fi
