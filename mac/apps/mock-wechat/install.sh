set -eu
mkdir -p ~/Applications
tar -C ~/Applications -xzf WeChat.app.tgz
codesign --verify --strict ~/Applications/WeChat.app
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister \
  -f ~/Applications/WeChat.app
