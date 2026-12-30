"""OSWorld 2.1 (arXiv 2606.29537): long pieces of work on an Ubuntu desktop, which take a person a median of 1.6 hours.
All of its 108.

Its authors keep the tasks behind a sign-in at Hugging Face, so that no agent finds their answers. Whoever converts them
has agreed to that there, and neither the tasks nor what they become belongs in a repository or a package.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import requests
from kit import CACHE, Git, TaskFolder

# As benchmark_releases/osworld-v2.1.json of the authors names all of them.
SOURCES = (
    Git("https://github.com/xlang-ai/OSWorld-V2", "3d778a3c9a34a079316f70df023b166700445792"),
)
TASKS = ("xlangai/osworld_v2_tasks", "0a1aadad95aa79b00b3783e717d865089ab06e26")
FILES = ("xlangai/osworld_v2_assets_gated", "384b3834faba5700a7b589e6cc181490c9808949")
HERE = Path(__file__).parent
# The original counts an agent's steps, 500, and not the time. Each part of a task with several has all of them.
LIMIT_S = 7200
COMPUTER = {"image": "osworld2", "made_by": "uv run adapters/osworld2/image.py"}
# The names of websites.py's.
SITES = (
    "awsconsole", "budgetwise", "calendar", "careerlink", "cloudcrm", "dinogame", "eventix", "expenseflow", "formcraft",
    "glbviewer", "insurance-claim", "interfacinglinux", "mailhub", "overleaf", "overleaf-collab", "reviewsphere",
    "slidepuzzle", "streamview", "studio.streamview", "teamchat", "travelhubpro", "trippza", "vaultbank",
    "visaapplication", "wandb",
)  # fmt: skip


def tasks(bench: Path) -> Iterator[TaskFolder]:
    kinds = {
        file.stem: sum(json.loads(file.read_text("utf-8")).values(), [])
        for file in sorted((bench / "evaluation_examples").glob("*.json"))
        if not file.stem.startswith("test_")
    }
    files = [
        fetched(*TASKS, path) for path, _ in listed(*TASKS) if re.fullmatch(r"task_\d+\.py", path)
    ]
    for task, file in zip(_about(bench, files), files, strict=True):
        text = file.read_text("utf-8")
        id_, say, user = task["id"], task["say"], _user(task["user_simulator"])
        gitlab = "desktop_env.controllers.gitlab" in text
        asks_a_model = re.search(r"\bgenerate_text\(|model_client", text) is not None
        yield Task(
            name=f"task-{id_}",
            say=[
                {
                    "id": "done" if len(say) == 1 else f"part_{number}",
                    "text": sentence,
                    "limit_s": LIMIT_S,
                    "judged": "once",
                }
                for number, sentence in enumerate(say, 1)
            ],
            grade=HERE / "grade.py",
            desktop={"computer": COMPUTER},
            tide={"user": user} if user else {},
            tests={
                "one_script.py": HERE.parent / "one_script.py",
                "judge.py": HERE / "judge.py",
                "judge.py.lock": HERE / "judge.py.lock",
                "task.py": file,
                "desktop_env": bench / "desktop_env",
                # What the authors' files have in common.
                "evaluation_examples/__init__.py": "",
                "evaluation_examples/task_class/__init__.py": "",
                "evaluation_examples/task_class/generated_task_utils.py": bench
                / "evaluation_examples/task_class/generated_task_utils.py",
            },
            origin={
                "id": id_,
                "kinds": [kind for kind, ids in kinds.items() if id_ in ids],
                "websites": websites(text),
                "gitlab": gitlab,
                "user_answers": user is not None,
                "judged_by_a_model": asks_a_model,
                "live_site": task["proxy"],
            },
            # Apart from the others: a check or a user that is a model, which costs money; a GitLab, which wants several
            # gigabytes of memory; and a real site that the original visits through a paid proxy, as it turns many
            # computers away.
            default=not (
                asks_a_model or gitlab or task["proxy"] or (user and user["kind"] == "informed")
            ),
        )


def _user(simulator: dict | None) -> dict | None:
    """The user who answers the agent's questions, as tide has them."""
    if simulator is None:
        return None
    if simulator["type"] == "scripted" and simulator.keys() == {"type", "default_response"}:
        return {"kind": "fixed", "response": simulator["default_response"].strip()}
    if simulator["type"] == "llm" and simulator.keys() <= {
        "type",
        "model",
        "knowledge",
        "instruction",
    }:
        return {"kind": "informed", "knowledge": simulator["knowledge"]}
    raise ValueError(f"A user of a kind that is not known: {simulator}")


def websites(text: str) -> list[str]:
    """The websites that a task's file names."""
    if "website" not in text.lower():
        return []
    return [site for site in SITES if re.search(rf"""["'/]{re.escape(site)}["'.]""", text)]


def _about(bench: Path, files: list[Path]) -> list[dict]:
    """What each file says of its task. Its class has to be loaded for that, which takes the original's packages."""
    script = ["uv", "run", "--quiet", "--locked", "--script", str(HERE / "judge.py")]
    asked = subprocess.run(
        [*script, "--about", str(bench), *map(str, files)],
        stdout=subprocess.PIPE,
        check=True,
        text=True,
    )
    about = json.loads(asked.stdout)
    if wrong := [f"{task['file']}: {task['error']}" for task in about if "error" in task]:
        raise ValueError("These tasks cannot be read:\n  " + "\n  ".join(wrong))
    return about


class Task(TaskFolder):
    """Its files are fetched when it is written: all together are five gigabytes."""

    def write(self, output: Path) -> Path:
        folder = super().write(output)
        names = {f"task_{self.origin['id']}"}
        if re.search(r"""["'/]shared/""", Path(self.tests["task.py"]).read_text("utf-8")):
            names.add("shared")
        for path, _ in listed(*FILES):
            if path.partition("/")[0] in names:
                there = folder / "tests/files" / path
                there.parent.mkdir(parents=True, exist_ok=True)
                source = fetched(*FILES, path)
                try:
                    os.link(source, there)  # not a second copy
                except OSError:  # on another disk
                    shutil.copyfile(source, there)
        (folder / "tests/files").mkdir(exist_ok=True)
        return folder


# ---- what is behind the sign-in ------------------------------------------------------------------


def listed(dataset: str, revision: str) -> list[tuple[str, int]]:
    """The path and size of every file in a ``dataset`` of Hugging Face, asked for at the first use."""
    there = _place(dataset, revision) / "files.json"
    if not there.exists():
        url, found = (
            f"https://huggingface.co/api/datasets/{dataset}/tree/{revision}?recursive=true",
            [],
        )
        while url:
            answer = _asked(url, dataset)
            found += [
                (file["path"], file["size"]) for file in answer.json() if file["type"] == "file"
            ]
            url = answer.links.get("next", {}).get("url")
        there.parent.mkdir(parents=True, exist_ok=True)
        there.write_text(json.dumps(found))
    return [tuple(file) for file in json.loads(there.read_text())]


def fetched(dataset: str, revision: str, path: str) -> Path:
    """A file of a ``dataset``, downloaded at the first use."""
    there = _place(dataset, revision) / path
    if not there.exists():
        url = f"https://huggingface.co/datasets/{dataset}/resolve/{revision}/{requests.utils.quote(path)}"
        there.parent.mkdir(parents=True, exist_ok=True)
        part = there.with_name(f"{there.name}.{os.getpid()}.part")
        with _asked(url, dataset, stream=True) as answer, part.open("wb") as file:
            shutil.copyfileobj(answer.raw, file, 1 << 20)
        part.rename(there)
    return there


def _place(dataset: str, revision: str) -> Path:
    return CACHE / "osworld2" / f"{dataset.partition('/')[2]}-{revision[:12]}"


def _asked(url: str, dataset: str, **options) -> requests.Response:
    """The answer to whoever is signed in on this computer (``uvx hf auth login``, or HF_TOKEN)."""
    home = Path(os.environ.get("HF_HOME", Path.home() / ".cache/huggingface"))
    kept = home / "token"
    token = os.environ.get("HF_TOKEN") or (kept.read_text().strip() if kept.is_file() else "")
    # Unpacked on the way: raw is what comes over the line.
    headers = {"Accept-Encoding": "identity"} | (
        {"Authorization": f"Bearer {token}"} if token else {}
    )
    answer = requests.get(url, headers=headers, timeout=300, **options)
    if answer.status_code in (401, 403):
        raise PermissionError(
            f"OSWorld 2.1 is behind a sign-in. Agree to its terms at https://huggingface.co/datasets/{dataset}, then "
            "sign in here with a token that can read: uvx --from huggingface_hub hf auth login"
        )
    answer.raise_for_status()
    return answer
