# Builds Blood Fall from its source, as its README says to: there is nothing to download ready-made.
set -eu
commit=c3fa6b0baa24a5822c90a2172175e2711e101720
# The compiler of Blood, the language it is written in: the version and the checksum that
# .github/workflows/ci.yml has there.
compiler=https://github.com/anomalyco/blood/releases/download/v0.0.25/blood-0.0.25-macos-arm64.tar.gz
sum=d480f13c805a11a829297fd5dcc9cb0cef71fbcbbacae87725dd3edaabdbe566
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
# The library its speech recogniser runs in is a part of the application. The recogniser's models, 2 GB,
# are left out: its microphone is off here.
scripts/fetch-local-models.sh dylib
scripts/bundle-macos.sh
ditto dist/BloodFall.app /Applications/BloodFall.app
codesign --verify --deep --strict /Applications/BloodFall.app

# What only the build needed goes.
cd /
rm -rf "$work" ~/.cache/blood
sudo rm -rf /Library/Developer/CommandLineTools
