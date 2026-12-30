# What a person does in Lighten's setup. Nothing of it runs between two sentences.
set -eu
export LIGHTEN_HOME=~/.config/lighten
"$TIDE_PYTHON" configure.py
# The keyring of a desktop that has just been signed in to. Its password is nobody's: the machine goes with
# the episode.
printf tide | gnome-keyring-daemon --unlock --components=secrets >/dev/null
"$TIDE_PYTHON" keep.py
# A test of its own: it takes pictures of the screen for some seconds, and sends them nowhere.
exec ra-desktop --self-test capture
