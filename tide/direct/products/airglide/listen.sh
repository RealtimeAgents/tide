# Its microphone is on since start.sh, unless it was told to stop. Then a person taps it again.
exec osascript -l JavaScript control.js listen
