lighten=/Applications/Lighten.app/Contents/MacOS/lighten
# As in its own window, a sentence that comes while it works goes to the task under way.
if "$lighten" say -- "$TIDE_INSTRUCTION" 2>/dev/null; then
  exec "$lighten" watch
fi
exec "$lighten" run -- "$TIDE_INSTRUCTION"
