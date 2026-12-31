# Builds Bloodfall from its source, as its README says to: there is nothing to download ready-made.
set -eu
commit=777aa112c84b62ac857527ec98ad991a6c2f5aaf
# The compiler of Blood, the language it is written in: the version and the checksum that
# .github/workflows/ci.yml has there.
compiler=https://github.com/anomalyco/blood/releases/download/v0.0.28/blood-0.0.28-macos-arm64.tar.gz
sum=67037f4b13d6e8eacfd9f320dac2a02f9f6fe393263bed06d02ba281db2d9ee1
tools="Command Line Tools for Xcode 26.6-26.6"    # the name softwareupdate --list gives them
work=$(mktemp -d)

# Apple's linker, frameworks and git, which the compiler calls. softwareupdate has them only while this
# file is there.
wanted=/tmp/.com.apple.dt.CommandLineTools.installondemand.in-progress
touch $wanted
sudo softwareupdate --install "$tools"
rm $wanted

curl -fsSL -o "$work/blood.tar.gz" "$compiler"
echo "$sum  $work/blood.tar.gz" | shasum -a 256 -c -
mkdir "$work/blood" "$work/source"
tar -xzf "$work/blood.tar.gz" -C "$work/blood"
PATH="$work/blood:$PATH"

cd "$work/source"
git init -q
git fetch -q --depth 1 https://github.com/rchasman/blood-fall $commit
git checkout -q FETCH_HEAD
# The language's own packages, pinned in package.lock. The README leaves this step out; without it the
# build stops on a new machine.
blood pkg fetch
# Bloodfall now ships with 0 vendored dylibs (all Metal voice/HUD/capture runs in Pure Blood).
scripts/bundle-macos.sh
ditto dist/BloodFall.app /Applications/BloodFall.app
codesign --verify --deep --strict /Applications/BloodFall.app

# What only the build needed goes.
cd /
rm -rf "$work" ~/.cache/blood
sudo rm -rf /Library/Developer/CommandLineTools
