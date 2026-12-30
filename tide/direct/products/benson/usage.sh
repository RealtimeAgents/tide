# Its log has a line for each request, also for one that was given up, which has no counts. Beside the
# input it counts what came from the cache. Its settings have the sum of all its requests, with what
# OpenRouter took for them. The difference is a few small questions of its own, such as which window a
# sentence moves, that are not in the log: they are one line here.
"$TIDE_PYTHON" - /logs/agent/benson/llm-requests.jsonl <<'END'
import json, os, plistlib, subprocess, sys

settings = subprocess.run(["defaults", "export", "com.kenveroworks.benson", "-"], capture_output=True)
days = json.loads(plistlib.loads(settings.stdout).get("jarvis.monthlyUsageBuckets", b"[]"))
left = {
    name: sum(day["stats"][name] for day in days)
    for name in ("totalInputTokens", "totalOutputTokens", "totalEstimatedUSD")
}
for line in open(sys.argv[1]):
    row = json.loads(line)
    call = {"at": row["at"], "model": row["model"]}
    if "inputTokens" in row:
        cached = row.get("cachedReadTokens", 0)
        call |= {"input_tokens": row["inputTokens"] + cached, "cached_input_tokens": cached}
        call["output_tokens"] = row["outputTokens"]
        left["totalInputTokens"] -= row["inputTokens"]
        left["totalOutputTokens"] -= row["outputTokens"]
    print(json.dumps(call))
if left["totalInputTokens"] > 0:
    small = {"input_tokens": left["totalInputTokens"], "output_tokens": left["totalOutputTokens"]}
    print(json.dumps({"model": os.environ["TIDE_MODEL"], **small}))
if days:
    print(json.dumps({"cost_usd": left["totalEstimatedUSD"]}))
END
