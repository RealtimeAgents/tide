"""A turn-based agent without a model that plays over MCP, to start your own from: it calls tide's
tools until one says that the episode has ended. Your model goes into ``decide``; this one moves the
pointer to a random place, so it solves nothing. It needs the ``mcp`` package, version 2, which
tide's own environment has.

    tide run --task TASK_ID --agent ../tide/examples/mcp_agent.yaml
"""

import asyncio
import random
import re
import sys

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

ADDRESS, TOKEN = sys.argv[1:]


def decide(goal: str, tools: list, seen: list) -> tuple[str, dict]:
    """The next tool and its arguments. A model gets all three as they are: each tool says what it
    is for and what it takes, and ``seen`` is the last answer, a text and the screenshot."""
    frame = int(re.findall(r"FRAME (\d+)", seen[0].text)[-1])  # a model reads the number itself
    return "gui_action", {"frame": frame, "action": "move", "x": random.randint(320, 960), "y": 360}


async def play(tide: Client) -> None:
    tools = (await tide.list_tools()).tools
    task = await tide.call_tool("task", {})  # reading it starts nothing
    goal = task.content[0].text
    if task.is_error:  # this run cannot be played over MCP, and the text says why
        raise SystemExit(goal)
    seen = await tide.call_tool("look", {})  # the first look starts the clock
    while "The episode has ended" not in seen.content[0].text:
        name, arguments = decide(goal, tools, seen.content)
        seen = await tide.call_tool(name, arguments)
        print(seen.content[0].text, flush=True)


async def main() -> None:
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with (
        # No timeout: an answer comes once the action has run.
        httpx2.AsyncClient(headers=headers, timeout=None) as http,
        Client(streamable_http_client(f"{ADDRESS}/mcp", http_client=http)) as tide,
    ):
        await play(tide)


asyncio.run(main())
