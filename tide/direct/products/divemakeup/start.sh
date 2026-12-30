# What a person does in Dive Makeup's first window and its settings, then the start.
#   onboarding              the first window is done with
#   provider, planner, decision   what it fills in for an OpenRouter key and a chosen model, at tide's address
#   approval_tier           "Full Auto": it never asks before it acts. Made for virtual machines
#   consented_ai_providers  "Agree" to who receives the screen and the words
#   allow_lan_plaintext_http  "Allow LAN HTTP": that address has no https
set -eu
umask 077
# At 127.0.0.1 it expects a model of this machine: it sends no key there and asks some models otherwise.
# So tide's address gets a second one, of a private network, though it stays in this machine: there Dive
# Makeup does as with OpenRouter.
host=10.255.255.1 port=${TIDE_MODEL_URL##*:}
url=http://$host:$port
sudo ifconfig lo0 alias $host
echo "rdr pass on lo0 inet proto tcp to $host port $port -> 127.0.0.1" | sudo pfctl -q -a com.apple/tide -Ef -
settings="$HOME/Library/Application Support/DiveMakeup"
logs=/logs/agent/divemakeup
mkdir -p "$settings" "$logs"
cat >"$settings/config.json" <<END
{
  "schema_version": 1,
  "provider": {"active": "custom", "custom_base_url": "$url", "custom_model": "$TIDE_MODEL"},
  "planner": {"enabled": true, "send_image": true, "base_url": "$url", "model": "$TIDE_MODEL"},
  "decision": {"strategy": "local_first", "backend": "structured", "structured_base_url": "$url", "structured_model": "openrouter/free"},
  "execution": {"startup_mode": "auto", "approval_tier": "full_auto"},
  "privacy": {"consented_ai_providers": ["custom:$host:screen", "custom:$host:text"], "allow_lan_plaintext_http": true},
  "ui": {"onboarding_completed": true}
}
END
printf '{"schema_version": 1, "step": "complete", "completed": true}' >"$settings/onboarding.json"
# It reads keys from the keychain alone. For such an address each of the three has its own there. The guest's
# password is the published image's.
service=com.webcasa.divemakeup
security unlock-keychain -p admin login.keychain
# Without its signer on this list macOS asks for the password when Dive Makeup reads the key.
team=$(codesign -dvv /Applications/DiveMakeup.app 2>&1 | sed -n 's/^TeamIdentifier=//p')
for account in provider.custom.api_key planner.api_key decision.custom.api_key; do
  security add-generic-password -U -A -s $service -a $account -w "$OPENROUTER_API_KEY" login.keychain
  security set-generic-password-partition-list -s $service -a $account -k admin \
    -S "apple-tool:,apple:,teamid:$team" login.keychain >/dev/null
done
for attempt in 1 2 3; do
  rm -f "$logs/app.log"
  open -g -a /Applications/DiveMakeup.app --stderr "$logs/app.log"
  if osascript -l JavaScript control.js ready; then exit 0; fi
  pkill -x dive-launcher
  while pgrep -x dive-launcher >/dev/null; do sleep 0.2; done
done
exit 1
