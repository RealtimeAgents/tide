# Builds Personal Agent OS from its source, as projects/voice-inbox/scripts/live-page/README.md has the user do it for its
# page command.
set -eu
commit=9ef5d0aae8807879735cd28656f9f8ce7f51afee
source=~/pa-framework
bin=~/.local/bin
work=$(mktemp -d)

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

# There is no git here, and calling macOS's opens a window that offers to install one. The product and Claude Code
# call it to see which commit they are in; the product then reads the file COMMIT.
printf '#!/bin/sh\nexit 1\n' >$bin/git
chmod 755 $bin/git

sum=73c2ffda84587494171c87bfd45b2740684713e903f470928ab6e09c60c72e85
curl -fsSL -o "$work/source.tar.gz" "https://codeload.github.com/coderexpert123/personal-agent-os/tar.gz/$commit"
echo "$sum  $work/source.tar.gz" | shasum -a 256 -c -
mkdir $source
tar -xzf "$work/source.tar.gz" -C $source --strip-components 1
cd $source
echo $commit >COMMIT
export PATH="$bin:$PATH"
for part in pa projects/voice-inbox; do
  # npm compares the packages with the checksums in package-lock.json. This one fetches a ready-made library besides.
  (cd $part && npm ci --no-audit --no-fund && npm run build)
  sum=c6fac315df023cf5efec45a3511e6515c6b0f7461a4a284b1b7a79c7ef8febe7
  echo "$sum  $part/node_modules/better-sqlite3/build/Release/better_sqlite3.node" | shasum -a 256 -c -
done

rm -rf "$work" ~/.npm
