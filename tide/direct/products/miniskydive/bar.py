"""MiniSkydive's floating bar, through the accessibility interface: no mouse, no clipboard, and the
application in front stays there."""

import ApplicationServices as ax
from AppKit import NSRunningApplication


def attribute(element, name):
    return ax.AXUIElementCopyAttributeValue(element, name, None)[1]


def find(name, start):
    """The element of the application's windows whose attribute ``name`` starts with ``start``."""

    def search(elements):
        for element in elements or ():
            if str(attribute(element, name)).startswith(start):
                return element
            if found := search(attribute(element, "AXChildren")):
                return found
        return None

    app = NSRunningApplication.runningApplicationsWithBundleIdentifier_("ai.miniskydive.app")[0]
    root = ax.AXUIElementCreateApplication(app.processIdentifier())
    return search(attribute(root, "AXWindows"))


def text_field():
    return find("AXPlaceholderValue", "Ask MiniSkydive")


def enter(text):
    field = text_field()
    ax.AXUIElementSetAttributeValue(field, "AXFocused", True)
    # Inserted, as typing does it: a new AXValue would be shown and never reach the application.
    ax.AXUIElementSetAttributeValue(field, "AXSelectedText", text)
    ax.AXUIElementPerformAction(field, "AXConfirm")


def notice():
    """The button that dismisses the notice about the microphone."""
    return find("AXHelp", "Dismiss")


def dismiss(button):
    ax.AXUIElementPerformAction(button, "AXPress")
