# What a person does in the application's first window and its settings, then the start.
set -eu
app=ai.openskydive.app
logs=/logs/agent/open-skydive-anil
case $TIDE_ACCOUNT in
  codex) provider="ChatGPT plan" ;;
  openrouter)
    provider=OpenRouter
    # It reads keys from the keychain alone. The guest's password is the published image's.
    security unlock-keychain -p admin login.keychain
    security add-generic-password -U -A -s $app -a OPENROUTER_API_KEY -w "$OPENROUTER_API_KEY" login.keychain
    # Without its signer on this list macOS asks for the password when the application reads the key.
    team=$(codesign -dvv /Applications/OpenSkydive.app 2>&1 | sed -n 's/^TeamIdentifier=//p')
    security set-generic-password-partition-list -s $app -a OPENROUTER_API_KEY -k admin \
      -S "apple-tool:,apple:,teamid:$team" login.keychain >/dev/null
    # Its calls go through tide.
    set -- --env OPENSKYDIVE_OPENROUTER_BASE_URL="$TIDE_MODEL_URL" ;;
esac
defaults write $app provider "$provider"
defaults write $app model "$TIDE_MODEL"
# The first window is done with, and "I understand" to whom the screen is sent.
defaults write $app onboarded -bool true
defaults write $app disclosureAccepted -bool true
# It may use the real mouse and keyboard, which its Drive mode does, and does not ask before it sends
# or deletes something.
defaults write $app driveConsent -bool true
defaults write $app mode drive
defaults write $app confirmRisky -bool false
# A log of each session, kept with the trial.
mkdir -p ~/.config/openskydive "$logs"
cat >~/.config/openskydive/config.toml <<END
log_sessions = true
runs_dir = "$logs"
END
open -g -a /Applications/OpenSkydive.app "$@"
exec "$TIDE_PYTHON" control.py ready
