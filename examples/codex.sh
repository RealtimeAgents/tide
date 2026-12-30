#!/bin/sh
# Codex plays one episode through tide's MCP server, without its shell, web search and other agents:
#
#     tide run --task TASK_ID --agent ../tide/examples/codex.yaml --model MODEL
#
# It signs in as it does on this machine; the rest of its own settings are left out.
export TIDE_TOKEN="$2"
cd "$(mktemp -d)" || exit
codex exec --model "${3##*/}" ${4:+-c model_reasoning_effort="$4"} --skip-git-repo-check --ignore-user-config --ephemeral --json \
  --disable shell_tool --disable unified_exec --disable multi_agent --disable apps --disable plugins \
  --disable goals --disable view_image --disable image_generation -c 'web_search="disabled"' \
  -c "mcp_servers.tide.url=\"$1/mcp\"" \
  -c 'mcp_servers.tide.bearer_token_env_var="TIDE_TOKEN"' \
  "Play one episode with the tide tools: call task, then look and act until a tool says it has ended." || exit
# An agent that exits before the end voids the episode. If the model stopped early, the world runs
# on without it; tide ends this script once the episode is over.
exec sleep 1d
