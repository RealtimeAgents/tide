# What a person does in Benson's first window and its settings, then the start.
#   hasCompletedOnboarding               the first window is done with
#   providerChoice, openRouter.modelID   OpenRouter and the model there
#   confirmDestructive                   "Confirm before risky actions" is off
#   updateQuestionAsked                  it does not ask whether to update itself, and stays this version
#   lastRunVersion                       no card tells what is new in this version
#   updateCardShown, updateCardPutOffAt  nor that there is a newer one: such cards cover a part of the screen
set -eu
if [ "$TIDE_INPUT" = speech ] && [ "$TIDE_LANGUAGE" = zh ]; then
  echo "Benson hears English alone here; product.yaml says why"
  exit 1
fi
app=com.kenveroworks.benson
logs=/logs/agent/benson
defaults write $app jarvis.hasCompletedOnboarding -bool true
defaults write $app jarvis.providerChoice openrouter
defaults write $app jarvis.openRouter.modelID "$TIDE_MODEL"
defaults write $app jarvis.confirmDestructive -bool false
defaults write $app jarvis.updateQuestionAsked -bool true
defaults write $app jarvis.lastRunVersion "$(defaults read /Applications/Benson.app/Contents/Info CFBundleShortVersionString)"
defaults write $app jarvis.updateCardShown 999.0
defaults write $app jarvis.updateCardPutOffAt -date "$(date -u '+%Y-%m-%d %H:%M:%S +0000')"
# It reads keys from the keychain alone. The guest's password is the published image's.
service=com.kenveroworks.benson.byok account=openrouter_api_key
security unlock-keychain -p admin login.keychain
security add-generic-password -U -A -s $service -a $account -w "$OPENROUTER_API_KEY" login.keychain
# Without its signer on this list macOS asks for the password when Benson reads the key.
team=$(codesign -dvv /Applications/Benson.app 2>&1 | sed -n 's/^TeamIdentifier=//p')
security set-generic-password-partition-list -s $service -a $account -k admin \
  -S "apple-tool:,apple:,teamid:$team" login.keychain >/dev/null
# Its logs go where they are kept with the trial.
mkdir -p "$logs" ~/Library/Logs
ln -s "$logs" ~/Library/Logs/Benson
if [ "$TIDE_INPUT" = speech ]; then
  support=~/Library/Application\ Support
  mkdir -p "$support/FluidAudio"
  mv "$support/benson-voice-pack" "$support/FluidAudio/Models"
fi
open -g -a /Applications/Benson.app
osascript -l JavaScript control.js ready
# With --speech there is no run.sh to answer its questions.
if [ "$TIDE_INPUT" = speech ]; then
  nohup osascript -l JavaScript control.js attend >"$logs/attend.log" 2>&1 </dev/null &
fi
