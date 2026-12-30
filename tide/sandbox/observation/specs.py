from __future__ import annotations

# Specs
"""The interactables spec the scene capture hands the page's probe: what a task's
[metadata.tide] interactables declare (tasks/task_format.py checked them when the task was read),
or the generic DOM default."""


def load_tool_spec(task) -> dict:
    """Return the task's interactables spec, or the generic DOM default when it declares none."""
    task_id = getattr(task, "task_id", None)
    declared = getattr(task, "interactables", None) or {}
    keys = getattr(task, "keys", None)
    return {
        "schema_version": 1,
        "task_id": task_id,
        "elements": declared.get("elements", []),
        "canvases": declared.get("canvases", []),
        "canvas_default_coverage": declared.get(
            "canvas_default_coverage", "not_applicable" if keys else "unsupported"
        ),
    }
