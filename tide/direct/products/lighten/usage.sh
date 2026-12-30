# Its log has a line for each call of a model, and at the start which models those are.
# A call that was broken off, as when the time is up, has no counts there.
"$TIDE_PYTHON" - /logs/agent/lighten/*.jsonl <<'END'
import json, sys

COUNTS = ("input_tokens", "cached_input_tokens", "output_tokens", "cost_usd")
for file in sys.argv[1:]:
    models = {}
    for line in open(file):
        row = json.loads(line)
        if row["kind"] == "run":
            models = {name: {"model": m["id"], "effort": m["effort"]} for name, m in row["models"].items()}
        elif row["kind"] == "model":
            print(json.dumps(models[row["model"]] | {name: row.get(name) for name in COUNTS}))
END
