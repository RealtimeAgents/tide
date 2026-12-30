# Signs the page command's models in and starts it, ready for the first sentence.
set -eu
umask 077
mkdir -p ~/.pa /logs/agent/personal-agent-os-page

# It starts Claude Code with next to none of its own environment and with --safe-mode, which leaves ~/.claude out. So
# the command itself has the account.
cat >~/.local/bin/claude <<END
#!/bin/sh
export ANTHROPIC_BASE_URL='$TIDE_MODEL_URL' ANTHROPIC_AUTH_TOKEN='$OPENROUTER_API_KEY' ANTHROPIC_API_KEY=
export DISABLE_AUTOUPDATER=1
exec ~/.local/share/claude/claude "\$@"
END
chmod 700 ~/.local/bin/claude

# Jev on the same account, where this version goes by another name. It is asked by the command and by live_mac.py.
echo "TYPESAFE_API_KEY=$OPENROUTER_API_KEY" >~/.pa/secrets.env
(cd ~/pa-framework && sed -i '' 's/jev-1\.16\.0/jev-1.16/' \
  pa/dist/src/lib/typesafe-client.js projects/voice-inbox/scripts/phone_steps.py)

# The command is kept running (page.mjs). It waits for the page, which the task opens later.
export PATH="$HOME/.local/bin:$PATH" PA_PYTHON="$TIDE_PYTHON" TYPESAFE_BASE_URL="$TIDE_MODEL_URL"
claude --version   # read from the disk once, before time counts
nohup node page.mjs claude-opus-5-6 >/logs/agent/personal-agent-os-page/page.log 2>&1 </dev/null &
until [ -S ~/.pa/tide.sock ]; do sleep 0.1; done
