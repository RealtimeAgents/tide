# Builds Personal Agent OS from its source, as its docs/QUICKSTART.md (steps 2 to 4) and docs/LIVE-MODE.md (section 9)
# have the user do it: there is nothing to download ready-made.
set -eu
commit=c82fa5a36a5f16bf0de52a9f49f4d30ee13819eb
tools="Command Line Tools for Xcode 26.6-26.6"    # the name softwareupdate --list gives them
source=~/pa-framework
bin=~/.local/bin
work=$(mktemp -d)

# Apple's compiler and git. softwareupdate has them only while this file is there. They stay: its guide asks for them,
# and without them macOS offers to install them whenever something calls git.
wanted=/tmp/.com.apple.dt.CommandLineTools.installondemand.in-progress
touch $wanted
sudo softwareupdate --install "$tools"
rm $wanted

url=https://nodejs.org/dist/v24.24.0/node-v24.24.0-darwin-arm64.tar.gz
sum=a729e07b7a04780eaf657544ab0a6d6c25a64a06f835cbc4caf50d9fe4126e14
curl -fsSL -o "$work/node.tar.gz" "$url"
echo "$sum  $work/node.tar.gz" | shasum -a 256 -c -
mkdir -p ~/.local/node
tar -xzf "$work/node.tar.gz" -C ~/.local/node --strip-components 1
ln -s ~/.local/node/bin/node ~/.local/node/bin/npm $bin

# Claude Code, which start.sh signs in.
url=https://downloads.claude.ai/claude-code-releases/2.1.358/darwin-arm64/claude
sum=82c0947e258f28cc8531d6d37fb367f06f2731c9bc06368a54038250c34b8d89
curl -fsSL -o "$work/claude" "$url"
echo "$sum  $work/claude" | shasum -a 256 -c -
mkdir -p ~/.local/share/claude
install -m 755 "$work/claude" ~/.local/share/claude/claude

here=$PWD
git init -q $source
cd $source
git fetch -q --depth 1 https://github.com/coderexpert123/personal-agent-os $commit
git checkout -q FETCH_HEAD
export PATH="$bin:$(dirname "$TIDE_PYTHON"):$PATH"
for part in pa projects/voice-inbox; do
  # npm compares the packages with the checksums in package-lock.json. This one fetches a ready-made library besides.
  (cd $part && npm ci --no-audit --no-fund && npm run build)
  sum=c6fac315df023cf5efec45a3511e6515c6b0f7461a4a284b1b7a79c7ef8febe7
  echo "$sum  $part/node_modules/better-sqlite3/build/Release/better_sqlite3.node" | shasum -a 256 -c -
done
# Live mode calls the command by this name.
ln -s $source/pa/dist/bin/pa.js $bin/pa
pa init
echo PA_OPERATOR_USER_ID=me >>~/.pa/secrets.env

# The application names the program it starts for all but hearing, seeing and pressing. Here that is live.py, which runs
# the product's own. It is named before the application is signed.
sed -i '' "s|\"\$here/live_mac.py\"|\"$here/live.py\"|" projects/voice-inbox/mac/build.sh
projects/voice-inbox/mac/build.sh
grep -q "$here/live.py" "$HOME/Applications/Live Mode.app/Contents/Resources/setup.json"

rm -rf "$work" ~/.npm
