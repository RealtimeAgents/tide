export PYTHONUTF8=1  # or Python would write in Windows' old code page
# Git's bash gives a program of Windows the paths in its variables as Windows writes them; a sentence that
# looks like one must stay as it is.
export MSYS2_ENV_CONV_EXCL=TIDE_INSTRUCTION
exec "$TIDE_PYTHON" control.py task
