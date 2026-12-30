"""Turn the tasks of another benchmark into tide's task folders:

uv run adapters/convert.py dynacu_bench --output temp/dynacu_bench
uv run tide run --task temp/dynacu_bench ...
"""

from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    names = sorted(file.parent.name for file in HERE.glob("*/adapter.py"))
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("benchmark", choices=names)
    parser.add_argument("--output", type=Path, help="the folder to put the tasks' folders in")
    parser.add_argument("--task", action="append", help="only this one; can be repeated")
    parser.add_argument(
        "--sound",
        action="store_true",
        help="also the tasks that take hearing, for an agent or a product that has it",
    )
    parser.add_argument(
        "--all", action="store_true", help="also those the benchmark's page here says are left out"
    )
    parser.add_argument(
        "--list", action="store_true", help="print the tasks' names, and write nothing"
    )
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="an option of the benchmark's own, which its page names; can be repeated",
    )
    asked = parser.parse_args()
    if not asked.list and asked.output is None:
        parser.error("--output says where the tasks go")
    sys.path.insert(0, str(HERE))  # for `from kit import ...`
    adapter = importlib.import_module(f"{asked.benchmark}.adapter")
    options = dict(one.split("=", 1) for one in asked.set)
    tasks = {
        task.name: task
        for task in adapter.tasks(*(one.fetch() for one in adapter.SOURCES), **options)
    }
    if unknown := sorted(set(asked.task or ()) - tasks.keys()):
        parser.error(f"{asked.benchmark} has no {', '.join(unknown)}; --list prints the names")
    chosen = [
        task
        for name, task in tasks.items()
        if (
            name in asked.task
            if asked.task
            else (asked.sound or not task.sound) and (asked.all or task.default)
        )
    ]
    if asked.list:
        print("\n".join(task.name for task in chosen))
        return 0

    from tide.tasks.folder import TaskError, load_task

    wrong = []
    for task in chosen:
        try:
            load_task(task.write(asked.output))
        except TaskError as error:
            wrong.append(str(error))
    print(f"{len(chosen) - len(wrong)} tasks are in {asked.output}")
    print("\n".join(wrong), file=sys.stderr, end="\n" if wrong else "")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
