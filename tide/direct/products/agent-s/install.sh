set -eu
work=$(mktemp -d)

url=https://github.com/simular-ai/Agent-S/releases/download/v0.3.22/Agent-S-macOS-0.3.22-arm64.dmg
sum=1789d017c0d92cd0648c8f0ac26041e91c514a996ebaca5b0563b355a2232de6
curl -fsSL -o "$work/agent-s.dmg" "$url"
echo "$sum  $work/agent-s.dmg" | shasum -a 256 -c -
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$work/disk" "$work/agent-s.dmg"
ditto "$work/disk/Agent S.app" "/Applications/Agent S.app"
hdiutil detach -quiet "$work/disk"
codesign --verify --deep --strict "/Applications/Agent S.app"

# Simulang, by which its agent reads windows, clicks and types, and Node.js, which runs it. They go
# where nvm would put them, one of the places Agent S looks in.
url=https://nodejs.org/dist/v24.24.0/node-v24.24.0-darwin-arm64.tar.gz
sum=a729e07b7a04780eaf657544ab0a6d6c25a64a06f835cbc4caf50d9fe4126e14
node=~/.nvm/versions/node/v24.24.0
curl -fsSL -o "$work/node.tar.gz" "$url"
echo "$sum  $work/node.tar.gz" | shasum -a 256 -c -
mkdir -p "$node"
tar -xzf "$work/node.tar.gz" -C "$node" --strip-components 1
# By itself Simulang brings the newest simulang-js. Since 12.0.0 that lacks functions Agent S calls, and
# its agent could neither read a window nor click (github.com/simular-ai/Agent-S/issues/517).
PATH="$node/bin:$PATH" npm install -g --no-audit --no-fund \
  @simular-ai/simulang@6.0.0 @simular-ai/simulang-js@10.1.0

# Claude Code, which is the agent on an OpenRouter account. Codex is there already.
url=https://downloads.claude.ai/claude-code-releases/2.1.358/darwin-arm64/claude
sum=82c0947e258f28cc8531d6d37fb367f06f2731c9bc06368a54038250c34b8d89
curl -fsSL -o "$work/claude" "$url"
echo "$sum  $work/claude" | shasum -a 256 -c -
install -m 755 "$work/claude" ~/.local/bin/claude
~/.local/bin/claude --version

rm -rf "$work"
