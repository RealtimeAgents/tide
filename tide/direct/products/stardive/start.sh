# What a person does in StarDive's first window and its settings, then the start.
set -eu
app=com.starixs.StarDive
logs=/logs/agent/stardive
case $TIDE_ACCOUNT in
  codex) provider="ChatGPT plan" ;;
  openrouter)
    provider=OpenRouter
    # It reads keys from the keychain alone. The guest's password is the published image's.
    security unlock-keychain -p admin login.keychain
    security add-generic-password -U -A -s $app -a OPENROUTER_API_KEY -w "$OPENROUTER_API_KEY" login.keychain
    # Without its signature on this list macOS asks for the password when StarDive reads the key.
    hash=$(codesign -dvvv /Applications/StarDive.app 2>&1 | sed -n 's/^CDHash=//p')
    security set-generic-password-partition-list -s $app -a OPENROUTER_API_KEY -k admin \
      -S "apple-tool:,apple:,cdhash:$hash" login.keychain >/dev/null
    # Its calls go through tide. For a model at 127.0.0.1 it has more patience than for
    # one elsewhere; 0.0.0.0 is this Mac as well. That this is http it wants to be told.
    set -- --env FREEFALL_OPENROUTER_BASE_URL="http://0.0.0.0:${TIDE_MODEL_URL##*:}" \
      --env FREEFALL_ALLOW_CLEARTEXT_BASE_URL=1 ;;
esac
defaults write $app provider "$provider"
defaults write $app model "$TIDE_MODEL"
# The first window and the greeting after it are done with.
defaults write $app onboarded -bool true
defaults write $app islandIntroduced -bool true
defaults write $app confirmRisky -bool false
defaults write $app companion -data "$(printf '{"memoryEnabled":false}' | xxd -p)"
# "I understand" to whom the screen is sent, for whichever model is chosen. With tide's address it names
# that as well.
defaults write $app disclosureRecipients -array OpenAI OpenRouter '"OpenRouter (0.0.0.0)"'
for company in Google OpenAI Anthropic Meta Mistral "Alibaba Cloud" xAI DeepSeek "Moonshot AI" "Zhipu AI" Amazon Microsoft Cohere; do
  defaults write $app disclosureRecipients -array-add "\"OpenRouter ($company model)\"" \
    "\"OpenRouter ($company model) (0.0.0.0)\""
done
# Its log and a record of each session are kept with the trial.
mkdir -p ~/.config/stardive ~/Library/Logs "$logs"
ln -s "$logs" ~/Library/Logs/StarDive
cat >~/.config/stardive/config.toml <<END
log_sessions = true
runs_dir = "$logs"
END
if [ "$TIDE_INPUT" = speech ]; then
  # A build from source has no recogniser until one is chosen under Settings, Voice. This is the first
  # of the two it offers there. It runs on the processor alone, where the other, Qwen3-ASR, needs a
  # graphics processor, and it tells Chinese from English by itself. It loads in some seconds; what is
  # said before that waits for it and is not lost.
  defaults write $app speechModel sensevoice:small
fi
open -g -a /Applications/StarDive.app "$@"
exec /opt/stardive/.venv/bin/python control.py ready
