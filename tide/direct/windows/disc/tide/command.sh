# What the SSH server runs for each command that comes (sshd_config).
. /c/tide/environment
exec bash -c "$SSH_ORIGINAL_COMMAND"
