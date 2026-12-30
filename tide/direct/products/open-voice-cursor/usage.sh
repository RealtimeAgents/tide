# Its recording of a session has a line for each request ("plan") and one for its counts, which a request
# that was broken off lacks. In no recording is the one it makes first in every episode, when start.sh
# opens a session: it tries the model on a picture.
"$TIDE_PYTHON" - /logs/agent/open-voice-cursor/*/events.jsonl <<'END'
import json, os, sys

print(json.dumps({"model": os.environ["TIDE_MODEL"]}))
for file in sys.argv[1:]:
    calls = {}
    for line in open(file):
        row = json.loads(line)
        if row["event"] == "plan":
            calls[row["id"]] = {"at": row["wall"], "model": row["model"]}
        elif row["event"] == "usage":
            counts = {f"{name}_tokens": int(row[name]) for name in ("input", "output")}
            calls[row["id"]] |= {"cached_input_tokens": int(row["cached"])} | counts
    for call in calls.values():
        print(json.dumps(call))
END
