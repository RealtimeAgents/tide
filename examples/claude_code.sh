#!/bin/sh
# Claude Code plays one episode through tide's MCP server, with the tide tools and no others:
#
#     tide run --task TASK_ID --agent ../tide/examples/claude_code.yaml --model MODEL
#
# It signs in as it does on this machine. The token is read from the environment, so that no command
# line of Claude Code's shows it.
export TIDE_TOKEN="$2"
cd "$(mktemp -d)" || exit
claude -p "Play one episode with the tide tools: call task, then look and act until a tool says it has ended." \
  --model "${3##*/}" ${4:+--effort "$4"} \
  --mcp-config '{"mcpServers": {"tide": {"type": "http", "url": "'"$1"'/mcp",
    "headers": {"Authorization": "Bearer ${TIDE_TOKEN}"}}}}' \
  --strict-mcp-config --allowedTools "mcp__tide__*" --tools "" --restricted \
  --no-session-persistence --output-format stream-json --verbose || exit
# An agent that exits before the end voids the episode. If the model stopped early, the world runs
# on without it; tide ends this script once the episode is over.
exec sleep 1d
