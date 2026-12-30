# What a person does with the keys in the product's settings, then the start of its server and its application, and
# live mode switched on.
set -eu
umask 077
logs=/logs/agent/personal-agent-os
app="$HOME/Applications/Live Mode.app"
mkdir -p "$logs" ~/.pa/voice-inbox
# Every sentence, what was decided and how long it took, and what its server says, kept with the trial.
ln -s "$logs" ~/.pa/voice-inbox/live-mode
ln -s "$logs/server.log" ~/.pa/logs/voice-inbox-server.log

# It starts Claude Code with next to none of its own environment and with --safe-mode, which leaves ~/.claude out. So
# the command itself has the account. OPUS is the model behind the name that live mode asks for.
cat >~/.local/bin/claude <<END
#!/bin/sh
export ANTHROPIC_BASE_URL='$TIDE_MODEL_URL' ANTHROPIC_AUTH_TOKEN='$OPENROUTER_API_KEY' ANTHROPIC_API_KEY=
export ANTHROPIC_DEFAULT_OPUS_MODEL='$TIDE_MODEL' DISABLE_AUTOUPDATER=1
exec ~/.local/share/claude/claude "\$@"
END
chmod 700 ~/.local/bin/claude

# Jev on the same account, where this version goes by another name. The server and live_mac.py each ask it.
echo "TYPESAFE_API_KEY=$OPENROUTER_API_KEY" >>~/.pa/secrets.env
echo "export TYPESAFE_BASE_URL='$TIDE_MODEL_URL'" >~/.pa/service-env.sh
(cd ~/pa-framework && sed -i '' 's/jev-1\.16\.0/jev-1.16/' \
  pa/dist/src/lib/typesafe-client.js projects/voice-inbox/scripts/phone_steps.py)

PATH="$HOME/.local/bin:$PATH" pa svc start voice-inbox
until curl -fs -o /dev/null http://127.0.0.1:8787/api/v1/health; do sleep 0.2; done

open -g -a "$app" --env TYPESAFE_BASE_URL="$TIDE_MODEL_URL"
until pgrep -qx LiveMac; do sleep 0.2; done
sleep 1
"$TIDE_PYTHON" say.py
