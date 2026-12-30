"""Tasks as tide runs them. A task is a folder (folder.py, docs/write_a_task.md), played on Linux and on a
Mac, whose grade.py needs only

    from tide.tasks import Grade

Or it is one of an installed package: the rest is the contract of those (contract.py), the
[metadata.tide] format of their task.toml, the adapters and task catalogs that packages register, and the
suites selected from them."""

from tide.tasks.grade import Grade

__all__ = ["Grade"]
