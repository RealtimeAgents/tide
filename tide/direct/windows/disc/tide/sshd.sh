# Runs at each sign-in, in the session of the desktop (first.ps1). The server gives a command only a few of the
# variables it has itself; the command gets the user's from here (command.sh).
export -p | grep -vE '^declare -x (PWD|OLDPWD|SHLVL|_)=' >/c/tide/environment
key=/etc/ssh/ssh_host_ed25519_key
[ -f $key ] || ssh-keygen -q -t ed25519 -N '' -f $key
exec /usr/bin/sshd -D -f /c/tide/sshd_config
