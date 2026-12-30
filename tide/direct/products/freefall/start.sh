# What a person does in Freefall's first window and its settings, then the start.
set -eu
app=ai.freefall.app
case $TIDE_ACCOUNT in
  codex) provider="ChatGPT plan" vendor=chatgpt ;;
  openrouter)
    provider=OpenRouter vendor=openrouter
    # It reads keys from the keychain alone. The guest's password is the published image's.
    security unlock-keychain -p admin login.keychain
    security add-generic-password -U -A -s $app -a OPENROUTER_API_KEY -w "$OPENROUTER_API_KEY" login.keychain
    # Without its signature on this list macOS asks for the password when Freefall reads the key.
    hash=$(codesign -dvvv /Applications/Freefall.app 2>&1 | sed -n 's/^CDHash=//p')
    security set-generic-password-partition-list -s $app -a OPENROUTER_API_KEY -k admin \
      -S "apple-tool:,apple:,cdhash:$hash" login.keychain >/dev/null
    # Its calls go through tide. For a model at 127.0.0.1 it has more patience than for
    # one elsewhere; 0.0.0.0 is this Mac as well. That this is http it wants to be told.
    set -- --env FREEFALL_OPENROUTER_BASE_URL="http://0.0.0.0:${TIDE_MODEL_URL##*:}" \
      --env FREEFALL_ALLOW_CLEARTEXT_BASE_URL=1 ;;
esac
defaults write $app provider "$provider"
defaults write $app model "$TIDE_MODEL"
defaults write $app onboarded -bool true
# "Use Drive" in the step that follows its first window. It needs Input Monitoring.
defaults write $app driveConsent -bool true
defaults write $app mode drive
defaults write $app modeChosen -bool true
defaults write $app driveStepShown -bool true
defaults write $app confirmRisky -bool false
defaults write $app companion -data "$(printf '{"memoryEnabled":false}' | xxd -p)"
# "I understand" to whom the screen is sent, for whichever model is chosen.
defaults write $app disclosureRecipients -array OpenAI OpenRouter
for company in Google OpenAI Anthropic Meta Mistral "Alibaba Cloud" xAI DeepSeek "Moonshot AI" "Zhipu AI" Amazon; do
  defaults write $app disclosureRecipients -array-add "\"OpenRouter ($company model)\""
done
# What that was said to cover: 2 is the wording of 0.4.0. Without it the window opens again.
defaults write $app disclosureScope -int 2
# Even with its questions off it asks before each click on something without a name, such as a drawing
# in a page; "floor" keeps that to tasks which delete, buy or sign in.
mkdir -p ~/.config/freefall /logs/agent/freefall
cat >~/.config/freefall/config.toml <<END
provider = "$vendor:$TIDE_MODEL"
gate_profile = "floor"
log_sessions = true
runs_dir = "/logs/agent/freefall"
END
open -g -a /Applications/Freefall.app "$@"
nohup osascript -l JavaScript confirm.js >/logs/agent/freefall/confirm.log 2>&1 </dev/null &
exec "$TIDE_PYTHON" control.py ready
