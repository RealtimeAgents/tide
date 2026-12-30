# Builds StarDive from its source, as its README says to do for one's own accounts. The application
# that is published for download works with its makers' paid account alone, which nothing in it
# changes (StarDiveEdition in its Info.plist). Takes some ten minutes.
set -eu
commit=da923d4967b59c94bd17a5997c77f68fa6a389cd   # v0.0.30
tools="Command Line Tools for Xcode 26.6-26.6"    # the name softwareupdate --list gives them
source=/opt/stardive

# Apple's compiler, git and make. softwareupdate has them only while this file is there.
wanted=/tmp/.com.apple.dt.CommandLineTools.installondemand.in-progress
touch $wanted
sudo softwareupdate --install "$tools"
rm $wanted

sudo mkdir -p $source
sudo chown "$(id -un)" $source
cd $source
git init -q
git fetch -q --depth 1 https://github.com/starixs/StarDive $commit
git checkout -q FETCH_HEAD
# "make app" as the README has it, but signed without a certificate of its own, which only somebody
# who builds again has a use for, and without the two test programs. It takes the first Python on
# the PATH, and the versions of all packages from pyproject.toml.
PATH="$(dirname "$TIDE_PYTHON"):$PATH" FREEFALL_BUNDLE_APP_ONLY=1 make app-adhoc
ditto app/build/StarDive.app /Applications/StarDive.app
codesign --verify --deep --strict /Applications/StarDive.app

# The application runs its Python part from this folder. What only the build needed goes.
rm -rf app .git ~/Library/Caches/pip
sudo rm -rf /Library/Developer/CommandLineTools

# The speech model start.sh names (228 MB), as Settings, Voice would download it: a fixed revision,
# whose checksum the command compares (src/freefall/audio/local_speech.py).
.venv/bin/stardive speech-model install sensevoice:small
