# What a person does in Wingsuit's first window and its settings, then the start.
#   provider, fastModel, strongModel   the account, and the one model its settings ask for
#   baseURL     another address for that account
#   welcomed    the first window is done with
#   autonomy    "Trusting": it asks before it pays or deletes, and seldom else
#   debug       "Debug log"; control.js needs it
set -eu
if [ "$TIDE_INPUT" = speech ]; then
  case ${TIDE_LANGUAGE:-en} in
    en) ;;
    *) echo "Wingsuit understands spoken English alone, not $TIDE_LANGUAGE"; exit 1 ;;
  esac
fi
app=ai.fyltre.wingsuit
support="$HOME/Library/Application Support/Wingsuit"
logs=/logs/agent/wingsuit
# Its settings put the key into the keychain. It reads this file as well, for which macOS asks nothing.
(umask 077 && echo "OPENROUTER_API_KEY=$OPENROUTER_API_KEY" >~/.wingsuit.env)
defaults write $app provider openrouter
defaults write $app baseURL "$TIDE_MODEL_URL"
defaults write $app fastModel "$TIDE_MODEL"
defaults write $app strongModel "$TIDE_MODEL"
defaults write $app welcomed -bool true
defaults write $app autonomy trusting
defaults write $app debug -bool true
# What it hears and answers, what it does, and the steps of each task, kept with the trial. It writes
# through a link only to a file that is there.
mkdir -p "$support" "$logs"
touch "$logs/Wingsuit.log" "$logs/Wingsuit-commands.log" "$logs/tasks.jsonl"
ln -s "$logs/Wingsuit.log" "$logs/Wingsuit-commands.log" ~/Library/Logs
ln -s "$logs/tasks.jsonl" "$support"
if [ "$TIDE_INPUT" = text ]; then
  open -g -a /Applications/Wingsuit.app --env WINGSUIT_NO_MIC=1
  exec osascript -l JavaScript control.js ready
fi

open -g -a /Applications/Wingsuit.app
osascript -l JavaScript control.js ready
# It does not say when its recogniser is ready, nor that it has none. So this says a word into the
# microphone (image.py) until the log has it; without its talk key Wingsuit does nothing with that.
tries=60
until grep -q ' heard: ' "$logs/Wingsuit.log"; do
  tries=$((tries - 1))
  [ $tries -gt 0 ] || { echo "Wingsuit hears nothing:"; tail -20 "$logs/Wingsuit.log"; exit 1; }
  say -v Samantha -a "BlackHole 2ch" hello
  sleep 2
done
osascript -l JavaScript control.js local
nohup osascript -l JavaScript control.js attend >"$logs/attend.log" 2>&1 </dev/null &
