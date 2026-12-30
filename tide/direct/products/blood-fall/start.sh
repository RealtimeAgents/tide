# What a person does under "Configure Brain..." in Blood Fall's menu, then the start.
#   BLOODFALL_SIM_CONTROL, BLOODFALL_SIM_EVENTS   the files control.py speaks with it through
#   BLOODFALL_TRACE                               it writes how long each step of a task took
set -eu
umask 077
app=/Applications/BloodFall.app
logs=/logs/agent/blood-fall
live=~/.config/blood-fall/live.log
mkdir -p "$logs"
touch "$logs/orders.jsonl" "$logs/events.jsonl"
# Its choice "OpenRouter" has a fixed address. "Custom (OpenAI)" asks in the very same way.
printf '%s' "$OPENROUTER_API_KEY" |
  $app/Contents/MacOS/BloodFall brain set --provider custom-openai --base-url "$TIDE_MODEL_URL" --model "$TIDE_MODEL" --api-key-stdin
# Its log lies beside its key and may be no link, so a copy is kept with the trial while it grows.
touch "$live"
nohup tail -n +1 -F "$live" >"$logs/live.log" 2>/dev/null </dev/null &
open -g -a $app --stderr "$logs/errors.log" --env BLOODFALL_TRACE="$logs/trace.jsonl" \
  --env BLOODFALL_SIM_CONTROL="$logs/orders.jsonl" --env BLOODFALL_SIM_EVENTS="$logs/events.jsonl"
exec "$TIDE_PYTHON" control.py ready
