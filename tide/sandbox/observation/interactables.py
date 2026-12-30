from __future__ import annotations

# Interactables
"""The canonical schema of a frame's browser interactables, which the capture binds to the
screenshot and hands the agent in desktop pixels. How a model is shown it is the agent's.
"""

import math
import re
from copy import deepcopy
from typing import Any

from tide.entity.actions import DESKTOP_SIZE, FrameGeometry

INTERACTABLES_SCHEMA_VERSION = "inspect_interactables.v1"
DESKTOP_WIDTH = 1920
DESKTOP_HEIGHT = 1080
MAX_ITEMS_PER_SECTION = 120
MAX_LABEL_CHARS = 160
MAX_CONTEXT_CHARS = 240
MAX_SEMANTIC_LABEL_CHARS = 320
MAX_WINDOWS = 16
CANVAS_COVERAGE = {
    "complete",
    "continuous_coordinate_space",
    "not_applicable",
    "unsupported",
}


def _clean_text(value: Any, limit: int = MAX_LABEL_CHARS) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) > limit:
        text = text[: max(0, limit - 1)] + "…"
    return text


def _number(value: Any, default: float = 0.0) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return default


def _rect(value: Any) -> list[int] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    nums = [_number(v, float("nan")) for v in value]
    if not all(math.isfinite(v) for v in nums):
        return None
    x1, y1, x2, y2 = nums
    x1, x2 = sorted((max(0.0, min(DESKTOP_WIDTH, x1)), max(0.0, min(DESKTOP_WIDTH, x2))))
    y1, y2 = sorted((max(0.0, min(DESKTOP_HEIGHT, y1)), max(0.0, min(DESKTOP_HEIGHT, y2))))
    if x2 <= x1 or y2 <= y1:
        return None
    return [round(x1), round(y1), round(x2), round(y2)]


def _point(value: Any, box: list[int] | None = None) -> list[int] | None:
    if isinstance(value, (list, tuple)) and len(value) == 2:
        x, y = (_number(value[0], float("nan")), _number(value[1], float("nan")))
        if math.isfinite(x) and math.isfinite(y):
            return [
                round(max(0, min(DESKTOP_WIDTH - 1, x))),
                round(max(0, min(DESKTOP_HEIGHT - 1, y))),
            ]
    if box:
        return [round((box[0] + box[2]) / 2), round((box[1] + box[3]) / 2)]
    return None


# Roles whose ``checked`` state is meaningful. The DOM extractor reads ``el.checked`` from every
# input element, and that property is a boolean (False) on text/search/number/submit inputs too.
CHECKABLE_ROLES = frozenset({"checkbox", "radio", "switch", "menuitemcheckbox", "menuitemradio"})


def _item(raw: dict, index: int, section: str) -> dict | None:
    box = _rect(raw.get("bbox"))
    if box is None:
        return None
    role = _clean_text(raw.get("role") or raw.get("tag") or "control", 48)
    input_type = _clean_text(raw.get("input_type"), 32)
    checkable = role in CHECKABLE_ROLES or input_type in {"checkbox", "radio"}
    actions = sorted({_clean_text(action, 32) for action in raw.get("actions", []) if action})
    reasons = sorted(
        {_clean_text(reason, 64) for reason in raw.get("unavailable_reasons", []) if reason}
    )
    item_id = _clean_text(raw.get("id"), 96) or f"dom-{index + 1:04d}"
    label = _clean_text(raw.get("label"))
    context = _clean_text(raw.get("context"), MAX_CONTEXT_CHARS)
    semantic_label = _clean_text(
        raw.get("semantic_label") or label or context, MAX_SEMANTIC_LABEL_CHARS
    )
    item = {
        "id": item_id,
        "dom_order": int(_number(raw.get("dom_order"), index)),
        "source": _clean_text(raw.get("source") or "dom", 32),
        "role": role,
        "label": label,
        "context": context,
        "semantic_label": semantic_label,
        "tag": _clean_text(raw.get("tag"), 32),
        "input_type": input_type,
        "bbox": box,
        "click_point": _point(raw.get("click_point"), box),
        "actions": actions,
        "state": {
            "enabled": bool(raw.get("enabled", section != "visible_but_unavailable")),
            "readonly": bool(raw.get("readonly", False)),
            "editable": bool(raw.get("editable", False)),
            "checked": (
                raw.get("checked") if checkable and isinstance(raw.get("checked"), bool) else None
            ),
            "selected": raw.get("selected") if isinstance(raw.get("selected"), bool) else None,
            "expanded": raw.get("expanded") if isinstance(raw.get("expanded"), bool) else None,
            "modal_scope": bool(raw.get("modal_scope", False)),
            "occluded": bool(raw.get("occluded", False)),
        },
        "unavailable_reasons": reasons,
        "availability": section,
    }
    # Present only when the extractor ran for a text-observation model.
    for key in ("visible_content", "select_options", "select_multiple"):
        if key in raw:
            item[key] = raw[key]
    if isinstance(raw.get("input_constraints"), dict):
        item["input_constraints"] = raw["input_constraints"]
    if "focused" in raw:
        item["state"].update(
            focused=bool(raw.get("focused")),
            value=_clean_text(raw.get("value"), 160),
            text_selected=bool(raw.get("text_selected")),
        )
    frame_path = _clean_text(raw.get("frame_path"), 128)
    if frame_path:
        item["frame_path"] = frame_path
    canvas_id = _clean_text(raw.get("canvas_id"), 128)
    if canvas_id:
        item["canvas_id"] = canvas_id
    if section == "canvas_surfaces":
        item["canvas_bbox_screen"] = list(box)
        item["css_size"] = _size(raw.get("css_size"))
        item["backing_size"] = _size(raw.get("backing_size"))
        item["device_pixel_ratio"] = _number(raw.get("device_pixel_ratio"), 1.0)
        backing = item["backing_size"] or item["css_size"]
        if backing:
            item["canvas_coordinate_transform"] = {
                "from": "canvas_backing_px" if item["backing_size"] else "canvas_css_px",
                "to": "desktop_px",
                "scale_x": (box[2] - box[0]) / backing[0],
                "scale_y": (box[3] - box[1]) / backing[1],
                "offset_x": box[0],
                "offset_y": box[1],
            }
        else:
            item["canvas_coordinate_transform"] = None
        coverage = _clean_text(raw.get("internal_target_coverage"), 48)
        item["internal_target_coverage"] = (
            coverage if coverage in CANVAS_COVERAGE else "unsupported"
        )
        item["internal_target_count"] = max(0, int(_number(raw.get("internal_target_count"))))
        interaction = _clean_text(raw.get("interaction"), 240)
        if interaction:
            item["interaction"] = interaction
        target_map = _canvas_target_map(raw.get("internal_target_map"))
        if target_map:
            item["internal_target_map"] = target_map
    return item


def _size(value: Any) -> list[int] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    width, height = round(_number(value[0])), round(_number(value[1]))
    return [width, height] if width > 0 and height > 0 else None


def _canvas_target_map(value: Any) -> dict | None:
    if not isinstance(value, dict) or value.get("kind") != "grid":
        return None
    columns = [_clean_text(label, 32) for label in value.get("column_labels", [])[:40] if label]
    rows = [_clean_text(label, 32) for label in value.get("row_labels", [])[:40] if label]
    origin = _point(value.get("origin"))
    step = value.get("step")
    if (
        not columns
        or not rows
        or origin is None
        or not isinstance(step, (list, tuple))
        or len(step) != 2
    ):
        return None
    step_x = _number(step[0], float("nan"))
    step_y = _number(step[1], float("nan"))
    if not math.isfinite(step_x) or not math.isfinite(step_y):
        return None
    return {
        "kind": "grid",
        "column_labels": columns,
        "row_labels": rows,
        "origin": origin,
        "step": [step_x, step_y],
        "target_count": len(columns) * len(rows),
    }


def _items(raw: dict, section: str) -> tuple[list[dict], bool]:
    values = raw.get(section) if isinstance(raw.get(section), list) else []
    normalized = []
    for index, value in enumerate(values[:MAX_ITEMS_PER_SECTION]):
        if isinstance(value, dict):
            item = _item(value, index, section)
            if item:
                normalized.append(item)
    normalized.sort(key=lambda item: (item["dom_order"], item["id"]))
    return normalized, len(values) > MAX_ITEMS_PER_SECTION


def _window(raw: dict, index: int) -> tuple[dict, bool]:
    actionable, actionable_truncated = _items(raw, "actionable_now")
    unavailable, unavailable_truncated = _items(raw, "visible_but_unavailable")
    canvases, canvases_truncated = _items(raw, "canvas_surfaces")
    interactables = actionable + unavailable + canvases
    interactables.sort(key=lambda item: (item["dom_order"], item["id"], item["availability"]))
    scene = raw.get("scene") if isinstance(raw.get("scene"), dict) else {}
    return (
        {
            "window_id": _clean_text(raw.get("window_id") or scene.get("target_id"), 128)
            or f"window-{index + 1}",
            "title": _clean_text(raw.get("title") or scene.get("title"), 200),
            "active": bool(raw.get("active", False)),
            # Accessibility capture exists only for text-observation models.
            **({"ax_tree": raw["ax_tree"]} if isinstance(raw.get("ax_tree"), str) else {}),
            **({"ax_text": raw["ax_text"]} if isinstance(raw.get("ax_text"), list) else {}),
            **(
                {"ax_capture": raw["ax_capture"]} if isinstance(raw.get("ax_capture"), dict) else {}
            ),
            "interactables": interactables,
        },
        actionable_truncated or unavailable_truncated or canvases_truncated,
    )


def canonical_result(
    raw: dict | None,
    *,
    observation_id: str,
    screenshot_sha256: str,
    captured_at: float,
    task_id: str | None = None,
    frame_geometry: FrameGeometry | None = None,
) -> dict:
    """Normalize an extractor result into the versioned, bounded canonical contract."""
    raw = raw if isinstance(raw, dict) else {}
    scene_raw = raw.get("scene") if isinstance(raw.get("scene"), dict) else {}
    binding_raw = raw.get("binding") if isinstance(raw.get("binding"), dict) else {}
    status = (
        scene_raw.get("status")
        if scene_raw.get("status") in {"ok", "unsupported", "error"}
        else "error"
    )
    geometry = frame_geometry or FrameGeometry(DESKTOP_SIZE, DESKTOP_SIZE)
    screen_width, screen_height = geometry.screen_size
    result = {
        "schema_version": INTERACTABLES_SCHEMA_VERSION,
        "task_id": task_id,
        "observation": {
            "observation_id": observation_id,
            "screenshot_sha256": screenshot_sha256,
            "captured_at": float(captured_at),
        },
        "scene": {
            "status": status,
            "kind": _clean_text(scene_raw.get("kind") or "unknown", 48),
            "application": _clean_text(scene_raw.get("application"), 80),
            "target_id": _clean_text(scene_raw.get("target_id"), 128),
            "url": _clean_text(scene_raw.get("url"), 500),
            "title": _clean_text(scene_raw.get("title"), 200),
            "reason": _clean_text(scene_raw.get("reason"), 160),
        },
        "binding": {
            "stable": bool(binding_raw.get("stable", status != "ok")),
            "unstable": bool(binding_raw.get("unstable", False)),
            "revision": _clean_text(binding_raw.get("revision"), 128),
            "fingerprint": _clean_text(binding_raw.get("fingerprint"), 128),
            "reason_codes": sorted(
                {_clean_text(v, 64) for v in binding_raw.get("reason_codes", []) if v}
            ),
        },
        "coordinate_space": {
            "name": "desktop_px",
            "origin": "top_left",
            "width": screen_width,
            "height": screen_height,
        },
        "frame_geometry": geometry.to_dict(),
        "actionable_now": [],
        "visible_but_unavailable": [],
        "keyboard_actions": [],
        "canvas_surfaces": [],
        "windows": [],
        "warnings": sorted({_clean_text(v, 160) for v in raw.get("warnings", []) if v}),
        "limitations": sorted({_clean_text(v, 160) for v in raw.get("limitations", []) if v}),
        "truncated": False,
    }
    raw_windows = raw.get("windows") if isinstance(raw.get("windows"), list) else []
    if not raw_windows and status == "ok":
        raw_windows = [
            {
                **raw,
                "window_id": scene_raw.get("target_id"),
                "title": scene_raw.get("title"),
                "active": True,
            }
        ]
    for index, value in enumerate(raw_windows[:MAX_WINDOWS]):
        if not isinstance(value, dict):
            continue
        window, truncated = _window(value, index)
        result["windows"].append(window)
        result["truncated"] = result["truncated"] or truncated
    if len(raw_windows) > MAX_WINDOWS:
        result["truncated"] = True

    active_window = next((window for window in result["windows"] if window["active"]), None)
    if active_window is None and result["windows"]:
        active_window = result["windows"][0]
    for window in result["windows"]:
        window["active"] = window is active_window
    if active_window is not None:
        result["actionable_now"] = [
            deepcopy(item)
            for item in active_window["interactables"]
            if item["availability"] == "actionable_now"
        ]
        result["visible_but_unavailable"] = [
            deepcopy(item)
            for item in active_window["interactables"]
            if item["availability"] == "visible_but_unavailable"
        ]
        result["canvas_surfaces"] = [
            deepcopy(item)
            for item in active_window["interactables"]
            if item["availability"] == "canvas_surfaces"
        ]
        # Accessibility wrappers around WebGL/map canvases are commonly exposed as a large
        # tabindex-enabled ``region``. The DOM extractor can only infer a generic click for such a
        # wrapper, but a plain map/canvas click often has no visual effect. Advertise exploratory
        # viewport gestures instead so models do not treat the absence of click feedback as a bug.
        canvases = result["canvas_surfaces"]
        for item in result["actionable_now"]:
            if item.get("role") != "region" or item.get("actions") != ["click"]:
                continue
            box = item.get("bbox")
            if not box:
                continue
            area = (box[2] - box[0]) * (box[3] - box[1])
            if area <= 0:
                continue
            for canvas in canvases:
                canvas_box = canvas.get("bbox")
                if not canvas_box:
                    continue
                overlap_width = max(0, min(box[2], canvas_box[2]) - max(box[0], canvas_box[0]))
                overlap_height = max(0, min(box[3], canvas_box[3]) - max(box[1], canvas_box[1]))
                if overlap_width * overlap_height >= area * 0.9:
                    item["actions"] = ["drag", "scroll"]
                    for window_item in active_window["interactables"]:
                        if window_item.get("availability") == "actionable_now" and window_item.get(
                            "id"
                        ) == item.get("id"):
                            window_item["actions"] = ["drag", "scroll"]
                    break
    keys = raw.get("keyboard_actions") if isinstance(raw.get("keyboard_actions"), list) else []
    for value in keys[:MAX_ITEMS_PER_SECTION]:
        if not isinstance(value, dict) or not value.get("key"):
            continue
        result["keyboard_actions"].append(
            {
                "id": _clean_text(value.get("id") or f"key:{value['key']}", 96),
                "key": _clean_text(value["key"], 48),
                "label": _clean_text(value.get("label") or value["key"]),
                "source": _clean_text(value.get("source") or "scenario_declared", 32),
            }
        )
    result["keyboard_actions"].sort(key=lambda item: (item["id"], item["key"]))
    if len(keys) > MAX_ITEMS_PER_SECTION:
        result["truncated"] = True
    return result
