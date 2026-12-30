"""What a task lets the model's input do: the chords refused, where pointer input may land, how key
input keeps the task's focus. A task gives its policy (tasks/contract.py Task.action_policy), and
GuestEnvironment checks each action against it (sandbox/actions.py _reject)."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tide.sandbox.machine import Machine
    from tide.tasks.contract import Capabilities


@dataclass(frozen=True)
class ActionPolicy:
    # Chords refused, each a frozenset of key identities as GuestEnvironment._key_chord gives them,
    # with what the model is told of the keys it pressed ({chord}). A chord matches when its keys are
    # pressed, possibly with further modifiers held; the first that does gives the words.
    blocked_chords: Mapping[frozenset[str], str]
    # The desktop-pixel rectangles (x, y, width, height) pointer actions must land in, any of them
    # for each point; None or none: anywhere, unless no_region_refusal says otherwise.
    pointer_region: Callable[[], Sequence[tuple[int, int, int, int]] | None]
    # Called before key input; returns True when it had to restore focus.
    ensure_focus: Callable[[], bool]
    # Key identities the task takes; None: any key.
    allowed_keys: frozenset[str] | None = None
    # Pointer action types refused outright (e.g. {"right_click"}); empty: none refused. A blocked
    # right_click also refuses every other pointer action with the right button but mouse_up.
    blocked_pointer_actions: frozenset[str] = frozenset()
    # Refuse the page-reload shortcuts (Capabilities.reload_discards_episode).
    refuse_reload: bool = False
    # Refuse Ctrl/Meta+wheel, with which Chrome zooms the page and displaces every mark.
    refuse_zoom_scroll: bool = False
    # What pointer_region is, a "page" or an application's "window", for a person who plays.
    region: str = "window"
    # What the model is told when a pointer action ({action}) outside pointer_region is refused.
    region_refusal: str = (
        "{action} lands outside the application's window: only the window can be used, not the "
        "desktop around it"
    )
    # Set: while pointer_region gives no rectangle, every pointer action ({action}) but mouse_up is
    # refused with these words, and ensure_focus is called to bring the region back for the next
    # action.
    # None: pointer input may then land anywhere.
    no_region_refusal: str | None = None
    # The machine's other names for keys, each with the usual one (Machine.key_aliases).
    key_aliases: Mapping[str, str] = field(default_factory=dict)


# refuse_reload refuses F5/BrowserRefresh and Ctrl/Meta+R.
PAGE_RELOAD_KEYS = frozenset({"f5", "browserrefresh"})

# The model acts on the page only. These chords operate Chrome itself (address bar, tabs,
# windows, history, menus, dialogs, find, zoom, developer tools), so a page's policy refuses them.
# On the keypad, without Num Lock, 4, 6 and 7 are left, right and home, 9 and 3 page up and down.
BROWSER_SHORTCUTS = frozenset(
    frozenset(chord.split("+"))
    for chord in (
        "f1", "f3", "f6", "f7", "f10", "f11", "f12", "shift+escape",
        "ctrl+l", "alt+d", "ctrl+k", "ctrl+e",
        "ctrl+t", "ctrl+n", "ctrl+w", "ctrl+f4", "ctrl+q", "alt+f4",
        "ctrl+tab", "ctrl+pageup", "ctrl+pagedown", "ctrl+num9", "ctrl+num3",
        *(f"ctrl+{digit}" for digit in "123456789"),
        "alt+arrowleft", "alt+arrowright", "alt+home", "alt+num4", "alt+num6", "alt+num7",
        "alt+f", "alt+e", *(f"alt+shift+{letter}" for letter in "ainprt"),
        "ctrl+f", "ctrl+g", "ctrl+h", "ctrl+j", "ctrl+d", "ctrl+p", "ctrl+s", "ctrl+o", "ctrl+u",
        "ctrl+shift+i", "ctrl+shift+j", "ctrl+shift+c", "ctrl+shift+a", "ctrl+shift+b",
        "ctrl+shift+m", "ctrl+shift+o", "ctrl+shift+delete",
        "ctrl+=", "ctrl+-", "ctrl+0", "ctrl+plus", "ctrl+minus", "ctrl+equal",
        "ctrl+add", "ctrl+subtract",
    )
)  # fmt: skip


def browser_policy(scene_capture, capabilities: Capabilities) -> ActionPolicy:
    """A task played in a Chrome page: pointer input lands in the page's viewport, key input goes
    to the page, and Chrome's own shortcuts, the desktop's (Machine.escape_chords, as in
    desktop_policy), Ctrl/Meta+wheel and, where reloading discards or breaks off the episode,
    the reload shortcuts are refused. ``scene_capture`` (sandbox/observation/capture.py
    BrowserSceneCapture) has the machine and finds the viewport in each capture; without one, or
    before its first capture, pointer input may land anywhere; without one the desktop's shortcuts
    are not refused either, and nothing restores the focus."""
    machine = getattr(scene_capture, "guest", None)

    def pointer_region():
        rect = getattr(scene_capture, "page_rect", None)
        if rect is None:
            return None
        left, top, right, bottom = rect
        return ((left, top, right - left, bottom - top),)

    def ensure_focus():
        ensure = getattr(scene_capture, "ensure_page_focus", None)
        return bool(ensure()) if callable(ensure) else False

    return ActionPolicy(
        blocked_chords={
            **dict.fromkeys(
                machine.escape_chords if machine else (),
                "desktop shortcut {chord!r} is disabled: only the page can be used, not the "
                "desktop's windows, workspaces, menus or launchers",
            ),
            **dict.fromkeys(
                BROWSER_SHORTCUTS,
                "browser shortcut {chord!r} is disabled: only the page can be used, not the "
                "browser's address bar, tabs, menus or windows",
            ),
        },
        pointer_region=pointer_region,
        ensure_focus=ensure_focus,
        refuse_reload=capabilities.reload_discards_episode,
        refuse_zoom_scroll=True,
        region="page",
        region_refusal=(
            "{action} lands outside the page: only the page content can be used, not the "
            "browser's address bar, tabs or the desktop around it"
        ),
        key_aliases=machine.key_aliases if machine else {},
    )


def desktop_policy(
    machine: Machine,
    *,
    allowed_keys: frozenset[str] | None = None,
    blocked_pointer_actions: frozenset[str] = frozenset(),
) -> ActionPolicy:
    """A task played in a desktop application's window on ``machine``: pointer input lands in the
    window or its menus (Machine.window_rects, asked at each action), the window gets the focus
    before key input (Machine.focus_window), and the desktop's own shortcuts
    (Machine.escape_chords) are refused, Chrome's not.

    While there is no rectangle (the window is minimized or gone) every pointer action but
    mouse_up is refused, as it would land on the bare desktop, whose menus open other programs; the
    refusal calls focus_window, which brings a minimized window back for the next action. The
    action itself is not carried out on the window brought back: it was aimed at what the model
    saw before."""
    return ActionPolicy(
        blocked_chords=dict.fromkeys(
            machine.escape_chords,
            "desktop shortcut {chord!r} is disabled: only the application can be used, not the "
            "desktop's windows, workspaces, menus or launchers",
        ),
        pointer_region=machine.window_rects,
        ensure_focus=machine.focus_window,
        key_aliases=machine.key_aliases,
        allowed_keys=allowed_keys,
        blocked_pointer_actions=blocked_pointer_actions,
        no_region_refusal=(
            "{action} is disabled: the application's window is not on screen; it was asked to "
            "come back, so look again before using the pointer"
        ),
    )
