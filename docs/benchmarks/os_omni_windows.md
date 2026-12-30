# OS-Omni, one task on Windows

[OS-Omni](https://github.com/OS-Copilot/OS-Omni) (NeurIPS 2026, [paper](https://arxiv.org/abs/2611.34232)) has 48 tasks
for Windows. One is converted, `windows.notepad.append_text`, to play a task of another benchmark on tide's Windows: a
text file is open in Notepad, the agent writes twelve lines into it, and makes three small files in a new folder.
**It is not a real-time benchmark:** nothing on the screen moves by itself.

```bash
uv run adapters/convert.py os_omni_windows --output temp/os_omni_windows
uv run tide run --env windows --agent AGENT --bench os_omni_windows
```

It is played by [a finished product with a folder for Windows](../direct.md#on-windows).

The other 47 are not converted. They need applications and data of the authors' own machine.

## What is the same, and what is not

- **The words and the check are the original's.** Its PowerShell script reads the file of Notepad, and its runner
  compares the three others word for word. The first line of its set-up is run as it is; the window is opened by tide.
- **When it is judged.** The original looks once, when the agent says that it is done. Here the check runs whenever one
  of the four files has changed, and the task is done as soon as it passes.
- **Time instead of steps.** The original allows 300 steps. Here a task has 1800 seconds.
- **The system** is tide's Windows, whose user is `user`. The check's paths have `C:\Users\User`, which is the same place.

**What was tried.** On tide's Windows, by scripts that typed in Notepad: nothing done and half of it get 0, all of it
gets full marks. No model has played it yet.
