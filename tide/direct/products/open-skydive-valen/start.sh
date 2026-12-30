# What a person does in Open Skydive's first window: connect a model and start desktop control.
#   SKYDIVE_CODEX_ENABLED, SKYDIVE_CODEX_MODEL   the ChatGPT plan, through the Codex CLI, and its model
#   SKYDIVE_TIMINGS                              it writes how long each of its stages takes
# The rest is a message to its window, which control.js sends through the port.
set -eu
logs=/logs/agent/open-skydive-valen
mkdir -p "$logs"
open -g -a "/Applications/Open Skydive.app" --stdout "$logs/timings.log" --stderr "$logs/errors.log" \
  --env SKYDIVE_CODEX_ENABLED=1 --env SKYDIVE_CODEX_MODEL="$TIDE_MODEL" --env SKYDIVE_TIMINGS=1 \
  --args --remote-debugging-port=9222
exec sh ./control.sh ready
