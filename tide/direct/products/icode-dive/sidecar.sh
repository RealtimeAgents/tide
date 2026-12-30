#!/bin/sh
# iCode Dive starts this in place of its sidecar, to which it speaks in lines of JSON (docs/protocol.md of
# the project). The sidecar takes typed sentences, but no window of the application sends any, so
# control.js puts them into the same pipe. The sidecar leaves the windows of the process that started it
# out of what it sees; with exec that is the application still.
exec 3<&0
cat <&3 >/tmp/icode-dive.pipe &
exec /usr/local/bin/icode-dive-sidecar "$@" </tmp/icode-dive.pipe 3<&-
