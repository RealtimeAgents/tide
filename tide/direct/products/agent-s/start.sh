# What a person does in Agent S's first window and its settings, then the start: one agent, which works
# on this Mac, with its account.
set -eu
umask 077
app="/Applications/Agent S.app"
support="$HOME/Library/Application Support/Agent S"
logs=/logs/agent/agent-s
agent=$(uuidgen)
mkdir -p "$support" "$logs"
# Codex and Claude Code each write down what they do, and those records are kept with the trial.
case $TIDE_ACCOUNT in
  codex)
    harness=codex provider=codex-account
    # Agent S gives Codex a folder of its own, with a sign-in of its own.
    mkdir -p "$support/codex-account"
    ln -s ~/.codex/auth.json "$support/codex-account/auth.json"
    ln -s "$logs" "$support/codex-account/sessions" ;;
  openrouter)
    harness=claude-code provider=openrouter
    mkdir -p "$support/mac-agents/$agent/claude"
    ln -s "$logs" "$support/mac-agents/$agent/claude/projects"
    # It reads keys from the keychain alone. The guest's password is the published image's.
    service="Agent S · OpenRouter key"
    security unlock-keychain -p admin login.keychain
    security add-generic-password -U -A -s "$service" -a api-key -w "$OPENROUTER_API_KEY" login.keychain
    # Without its signer on this list macOS asks for the password when Agent S reads the key.
    team=$(codesign -dvv "$app" 2>&1 | sed -n 's/^TeamIdentifier=//p')
    security set-generic-password-partition-list -s "$service" -a api-key -k admin \
      -S "apple-tool:,apple:,teamid:$team" login.keychain >/dev/null ;;
esac
# The agent as its form for a new one would save it, but for "Auto approve" (autoApproveActions). With
# an agent there the first window, which sets up a Linux sandbox, does not come.
cat >"$support/agents.json" <<END
[{
  "config": {
    "id": "$agent", "name": "Sai", "privacy": "mac", "harness": "$harness", "provider": "$provider",
    "accountModels": {"codex-account": "$TIDE_MODEL"}, "codexSandboxMode": "fullAccess",
    "openRouterModel": "$TIDE_MODEL", "ollamaModel": "", "saiMachine": "", "saiModel": "auto",
    "autoApproveActions": true
  },
  "items": [], "sessions": {}
}]
END
defaults write ai.simular.agent-s SUEnableAutomaticChecks -bool false
open -g -a "$app"
exec osascript -l JavaScript control.js ready
