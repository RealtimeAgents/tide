# What a person does in Open Skydive's first window: connect a model and start desktop control.
#   SKYDIVE_CODEX_ENABLED, SKYDIVE_CODEX_MODEL   the ChatGPT plan, through the Codex CLI, and its model
#   SKYDIVE_CODEX_PATH                           the CLI, for which it does not look in ~/.local/bin here
#   SKYDIVE_TIMINGS                              it writes how long each of its stages takes
# The rest is a message to its window, which control.js sends through the port.
set -eu
logs=/logs/agent/open-skydive-valen
mkdir -p "$logs"
SKYDIVE_CODEX_ENABLED=1 SKYDIVE_CODEX_MODEL="$TIDE_MODEL" SKYDIVE_TIMINGS=1 \
  SKYDIVE_CODEX_PATH="$(cygpath -w ~/.local/bin/codex.exe)" \
  ~/"AppData/Local/Programs/Open Skydive/Open Skydive.exe" --remote-debugging-port=9222 \
  </dev/null >"$logs/timings.log" 2>"$logs/errors.log" &
exec sh ./control.sh ready
