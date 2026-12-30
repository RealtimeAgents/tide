"""What the Codex CLI on a guest tells of its calls to the model, written down, for the products that work
through it. Nothing about the calls changes: they go from Codex to the model as ever, through a WebSocket too.
Codex can report what it does to an address in its settings (OpenTelemetry's logs, as JSON), and this is one.
With one there it also asks ChatGPT at its start, and every 150 s for the turns since, what they cost: a small
request beside the others, which nothing waits for and no model answers. It cannot be switched off alone.

    python3 codex_usage.py --calls FILE

It prints the port it listens on; SETTING, with that port, goes into Codex's config.toml. It runs in the guest
and needs Python alone, 3.10 or later: tide is not installed there. FILE has a line for each request of a
model and another, with the counts, for each answer that came to its end. Which answer is whose, and which is
no call, evaluation/records/model_calls.py finds out. Of what else Codex tells nothing is written down."""

from __future__ import annotations

import argparse
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# To stand first in the file. As one key it opens no table, into which a setting added below would fall.
SETTING = """\
otel.exporter = {{ otlp-http = {{ endpoint = "http://127.0.0.1:{port}", protocol = "json" }} }}
"""
# Codex reports once a second, and when it is asked to end. One that is killed outright does not.
LATE_S = 1.5


def calls_in(report: dict) -> Iterator[dict]:
    """The requests and the answers among the events of a report."""
    scopes = (scope for resource in report["resourceLogs"] for scope in resource["scopeLogs"])
    for event in (event for scope in scopes for event in scope["logRecords"]):
        # Each value lies under the name of its type, such as {"intValue": "7"}.
        said = {one["key"]: next(iter(one["value"].values())) for one in event["attributes"]}
        name = said.get("event.name")
        # Over HTTP when no WebSocket opens; that way it also asks for other things than an answer.
        asked = name == "codex.websocket_request" or (
            name == "codex.api_request" and said["endpoint"] == "/responses"
        )
        answered = "input_token_count" in said
        if not asked and not answered:
            continue
        row = {
            "at": said["event.timestamp"],
            "conversation": said["conversation.id"],
            "model": said["model"],
        }
        if answered:
            row |= {
                "effort": said.get("model_reasoning_effort"),
                "input_tokens": int(said["input_token_count"]),
                "cached_input_tokens": int(said["cached_token_count"]),
                "output_tokens": int(said["output_token_count"]),
            }
        yield row


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", required=True)
    given = parser.parse_args()
    one_at_a_time = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            report = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            with one_at_a_time:
                file.write("".join(json.dumps(row) + "\n" for row in calls_in(report)))
                file.flush()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    with open(given.calls, "a", encoding="utf-8") as file:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        print(server.server_port, flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
