# control.js, run by the Node inside the application. Git's bash gives a program of Windows the paths in
# its variables as Windows writes them; a sentence that looks like one must stay as it is.
export MSYS2_ENV_CONV_EXCL=TIDE_INSTRUCTION
ELECTRON_RUN_AS_NODE=1 exec ~/"AppData/Local/Programs/Open Skydive/Open Skydive.exe" control.js "$1"
