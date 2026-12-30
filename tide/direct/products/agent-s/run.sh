set -eu
# Another sentence can come while this one is being handed over, and there is one text field for both.
lockf -k /tmp/agent-s-field.lock osascript -l JavaScript control.js say
exec osascript -l JavaScript control.js end
