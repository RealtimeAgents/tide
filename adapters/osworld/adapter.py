"""OSWorld (arXiv 2404.07972): tasks on an Ubuntu desktop with Chrome, LibreOffice, GIMP, VLC, VS Code and
Thunderbird. 359 of its 368: all that need no Google account, but for one."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Iterator
from pathlib import Path

import requests
from kit import CACHE, Git, TaskFolder

SOURCES = (Git("https://github.com/xlang-ai/OSWorld", "d8fa07996d58e6d0b88932502716d91b6feb3f6a"),)
HERE = Path(__file__).parent
# The tasks' files are in a dataset of the authors', which most tasks name without a commit. This was its last one.
FILES = "https://huggingface.co/datasets/xlangai/ubuntu_osworld_file_cache/resolve/"
FILES_COMMIT = "e28460ae734cb1b33901d232cef8747c20ccd677"
# setup.py's own for the step update_browse_history, and the name it keeps it by.
HISTORY = (
    f"{FILES}main/chrome/44ee5668-ecd5-4366-a6ce-c1c9b8d4e938/history_empty.sqlite?download=true"
)
# The original counts an agent's steps, 15 in its paper, and not the time. People took 112 seconds for the median
# task and up to about as long as this (its figure 4), which is also what Harbor's version of the tasks allows.
LIMIT_S = 900
# What the original's agents are told beside the task (mm_agents/prompts.py).
PASSWORD = "My computer's password is 'password', feel free to use it when you need sudo rights."
# The original's own Ubuntu. Its Docker provider gives it 4 GB and 4 processors, as tide does.
COMPUTER = {"image": "osworld", "made_by": "uv run adapters/osworld/image.py"}


def tasks(bench: Path) -> Iterator[TaskFolder]:
    examples = bench / "evaluation_examples"
    for domain, ids in json.loads((examples / "test_all.json").read_text("utf-8")).items():
        for id_ in ids:
            task = json.loads((examples / "examples" / domain / f"{id_}.json").read_text("utf-8"))
            if why_not(task):
                continue
            yield Task(
                name=f"{domain.replace('_', '-')}-{id_[:8]}",
                say=[
                    {
                        "id": "done",
                        "text": f"{task['instruction'].strip()}\n\n{PASSWORD}",
                        "limit_s": LIMIT_S,
                        "judged": "once",
                    }
                ],
                grade=HERE / "grade.py",
                desktop={"computer": COMPUTER},
                tests={
                    "one_script.py": HERE.parent / "one_script.py",
                    "judge.py": HERE / "judge.py",
                    "judge.py.lock": HERE / "judge.py.lock",
                    "osworld.json": json.dumps(task, ensure_ascii=False, indent=2),
                    "desktop_env": bench / "desktop_env",
                    **{
                        name: bench / name
                        for name in re.findall(
                            r'"path": "(evaluation_examples/[^"]+)"', json.dumps(task)
                        )
                    },
                },
                origin={
                    "id": id_,
                    "domain": domain,
                    "can_be_done": task["evaluator"]["func"] != "infeasible",
                    "live_site": task["proxy"],
                },
                # A real site that the original visits through a paid proxy, as it turns many computers away.
                default=not task["proxy"],
            )


def why_not(task: dict) -> str | None:
    """Why ``task`` is left out."""
    if any(step["type"] in ("googledrive", "login") for step in task.get("config", ())):
        return "it needs a Google account"
    if task["evaluator"]["func"] == "compare_image_text":
        return "its check needs PyTorch, two gigabytes for one task"
    return None


class Task(TaskFolder):
    """Its files are fetched when it is written: all together are a gigabyte."""

    def write(self, output: Path) -> Path:
        folder = super().write(output)
        files = folder / "tests/files"
        files.mkdir()
        for name, url in downloads(json.loads(self.tests["osworld.json"])).items():
            (files / name).write_bytes(fetched(url).read_bytes())
        return folder


def downloads(task: dict) -> dict[str, str]:
    """What the original downloads for ``task``: the address of each file by the name it keeps it by."""
    found = {}
    for step in (*task.get("config", ()), *task["evaluator"].get("postconfig", ())):
        if step["type"] == "download":
            for file in step["parameters"]["files"]:
                name = Path(file["path"]).name
                found[f"{uuid.uuid5(uuid.NAMESPACE_URL, file['url'])}_{name}"] = file["url"]
        elif step["type"] == "update_browse_history":
            found["history_new.sqlite"] = HISTORY
    for one in several(task["evaluator"].get("expected")):
        if one and one["type"] == "cloud_file":
            found.update(zip(several(one["dest"]), several(one["path"]), strict=True))
    return found


def several(one_or_more) -> list:
    return one_or_more if isinstance(one_or_more, list) else [one_or_more]


def fetched(url: str) -> Path:
    """The file at ``url``, downloaded at the first use."""
    url = url.replace(f"{FILES}main/", f"{FILES}{FILES_COMMIT}/")
    there = CACHE / "OSWorld-files" / str(uuid.uuid5(uuid.NAMESPACE_URL, url))
    if not there.exists():
        there.parent.mkdir(parents=True, exist_ok=True)
        answer = requests.get(url, timeout=300)
        answer.raise_for_status()
        part = there.with_suffix(".part")
        part.write_bytes(answer.content)
        part.rename(there)
    return there
