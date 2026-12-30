# It works through Codex or, on OpenRouter, Claude Code. Each has a log of its own with what every call
# used. Claude Code writes a line for each part of an answer; the last one has all of it. Both note a call
# when it is over, and not when it began: its time is left out.
"$TIDE_PYTHON" - /logs/agent/agent-s <<'END'
import json, pathlib, sys

COUNTS = ("input_tokens", "cached_input_tokens", "output_tokens")
answers = {}
for file in sorted(pathlib.Path(sys.argv[1]).rglob("*.jsonl")):
    model = {}
    for line in file.open():
        row = json.loads(line)
        said, answer = row.get("payload") or {}, row.get("message") or {}
        if row["type"] == "turn_context":
            model = {"model": said["model"], "effort": said.get("effort")}
        elif said.get("type") == "token_count" and said.get("info"):
            used = said["info"]["last_token_usage"]
            print(json.dumps(model | {name: used[name] for name in COUNTS}))
        elif row["type"] == "assistant" and answer["model"] != "<synthetic>":  # its own words, of an error
            answers[answer["id"]] = {name: answer[name] for name in ("model", "usage")}
for answer in answers.values():
    print(json.dumps(answer))
END
