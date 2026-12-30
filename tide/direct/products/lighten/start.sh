# What a person does in Lighten's setup, then the start.
set -eu
"$TIDE_PYTHON" configure.py
# The command starts the application and waits for it. It ends with 1 while that is getting ready.
code=1
while [ $code = 1 ]; do
  sleep 0.5
  code=0
  /Applications/Lighten.app/Contents/MacOS/lighten status || code=$?
done
# Why it does not start, the application says in this file alone.
[ $code = 0 ] || { cat ~/Library/Application\ Support/Lighten/data/permissions.json; exit $code; }
# Its speech model takes some 20 seconds to load, and what is said meanwhile is lost. How it stands, the
# log says when the talk key was held; audio_ms is there once the model has listened.
if [ "$TIDE_INPUT" = speech ]; then
  until cat /logs/agent/lighten/*.jsonl | grep utterance_times | tail -1 | grep -q audio_ms; do
    sh ./listen.sh; sleep 0.5; sh ./stop-listening.sh; sleep 1
  done
fi
