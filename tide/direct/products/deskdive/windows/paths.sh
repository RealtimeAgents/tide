# Where install.sh put DeskDive, and its logs, as programs of Windows write such paths.
export DESKDIVE="$(cygpath -m ~/AppData/Local/DeskDive/bin/deskdive.exe)"
export LOGS="$(cygpath -m /logs/agent/deskdive)"
export PYTHONUTF8=1  # or Python would write sentences in Windows' old code page
# Git's bash gives a program of Windows the paths in its variables as Windows writes them; a sentence that
# looks like one must stay as it is.
export MSYS2_ENV_CONV_EXCL=TIDE_INSTRUCTION
