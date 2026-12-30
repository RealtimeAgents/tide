"""Runs in the guest, for guest.py and desktop.py, with the Python that image.py puts there:

    in_guest.py ready          return once the desktop is there and Windows is no longer busy
    in_guest.py applications   note down the applications the Start menu shows; the version of each by its name
    in_guest.py start          start one that shows no window
    in_guest.py open           open windows one after the other, so that the last is in front; their ids
    in_guest.py windows        the windows there are, the front one first (System in tasks/stage.py)
    in_guest.py still-open     those of these windows that were not closed
    in_guest.py presses        a line for each button and key that goes down, and turn of the wheel

``start``, ``open`` and ``still-open`` read what they are about, a list as JSON: a RUNNING or the WINDOWs of a
desktop.yaml (tasks/desktop.py), or ids. It prints JSON, but for ``ready``, which prints nothing, and
``presses``, whose first line says that it has begun.
"""

import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import byref, wintypes
from pathlib import Path

NOTED = Path(__file__).with_name("applications.json")
# For each its name, what it starts, when that is a program, with the version of that, and its id in the shell's
# folder of applications, by which any can be started.
LOOK_UP = """
$links = @{}
$shell = New-Object -ComObject WScript.Shell
Get-ChildItem -Recurse -Filter *.lnk "$env:ProgramData/Microsoft/Windows/Start Menu", "$env:APPDATA/Microsoft/Windows/Start Menu" |
    ForEach-Object { $links[$_.BaseName] = $shell.CreateShortcut($_.FullName).TargetPath }
[Console]::OutputEncoding = [Text.Encoding]::UTF8
ConvertTo-Json @(Get-StartApps | ForEach-Object {
    $program = $links[$_.Name]
    if ($_.AppID -eq 'Microsoft.Windows.Explorer') { $program = "$env:windir/explorer.exe" }
    $version = $null
    if ($program) { $version = (Get-Item $program).VersionInfo.ProductVersion }
    @{name = $_.Name; id = $_.AppID; program = $program; version = $version}
})
"""
# Of the shell: the desktop, the taskbar, and what it keeps ready behind them.
NO_APPLICATION = ("Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
HWND, DWORD, LONG = wintypes.HWND, wintypes.DWORD, wintypes.LONG
VISIT = ctypes.WINFUNCTYPE(wintypes.BOOL, HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [VISIT, wintypes.LPARAM]
for name in ("IsWindow", "IsWindowVisible", "IsIconic", "IsZoomed", "SetForegroundWindow"):
    getattr(user32, name).argtypes = [HWND]
user32.GetWindow.argtypes, user32.GetWindow.restype = [HWND, wintypes.UINT], HWND
user32.FindWindowW.argtypes, user32.FindWindowW.restype = [wintypes.LPCWSTR] * 2, HWND
user32.GetForegroundWindow.restype = HWND
user32.GetWindowTextW.argtypes = [HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowLongW.argtypes = [HWND, ctypes.c_int]
user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(DWORD)]
user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
user32.SetWindowPos.argtypes = [HWND, HWND, *[ctypes.c_int] * 4, wintypes.UINT]
dwmapi.DwmGetWindowAttribute.argtypes = [HWND, DWORD, wintypes.LPVOID, DWORD]
kernel32.OpenProcess.argtypes = [DWORD, wintypes.BOOL, DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, DWORD, wintypes.LPWSTR, ctypes.POINTER(DWORD),
]  # fmt: skip


def wait_for(what, seconds, found, seen=lambda: ""):
    """What ``found`` returns once that is something. ``seen`` says for the error what there is instead."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := found():
            return value
        time.sleep(0.1)
    sys.exit(f"No {what} after {seconds} s{seen()}")


# ---- the applications --------------------------------------------------------------------------------
def note_applications():
    asked = ["powershell", "-NoProfile", "-Command", LOOK_UP]
    found = json.loads(subprocess.run(asked, capture_output=True, check=True).stdout)
    NOTED.write_text(json.dumps({one["name"]: one for one in found}), "utf-8")
    return {one["name"]: one["version"] for one in found}


def applications():
    return json.loads(NOTED.read_text("utf-8"))


def own_form(name):
    """A path as Windows writes it: File Explorer opens another folder for one with slashes. An address stays."""
    return os.path.normpath(name) if name[1:3] == ":/" else name


def start(wanted):
    app = applications().get(wanted["app"])
    if app is None:
        sys.exit(f"There is no application {wanted['app']}")
    words = [*wanted["arguments"], *([own_form(wanted["open"])] if wanted.get("open") else [])]
    if app["program"]:
        command = [app["program"], *words]
    elif words:
        sys.exit(
            f"{wanted['app']} is one of the Store's, which can be given no document and no words"
        )
    else:
        command = ["explorer.exe", rf"shell:AppsFolder\{app['id']}"]
    nothing = subprocess.DEVNULL
    subprocess.Popen(
        command, cwd=Path.home(), env=os.environ | wanted.get("environment", {}),
        stdin=nothing, stdout=nothing, stderr=nothing,
    )  # fmt: skip


# ---- the windows -------------------------------------------------------------------------------------
def text(read, window):
    held = ctypes.create_unicode_buffer(1024)
    read(window, held, len(held))
    return held.value


def attribute(window, number, value):
    """What the window manager says of it; ``value`` as it was when that says nothing."""
    dwmapi.DwmGetWindowAttribute(window, number, byref(value), ctypes.sizeof(value))
    return value


def work_area():
    """All there is above the taskbar."""
    area = wintypes.RECT()
    user32.SystemParametersInfoW(0x30, 0, byref(area), 0)
    return area


def outline(window):
    """Left, top, width and height of the window, and of what is drawn of it: around that is an unseen edge."""
    whole = wintypes.RECT()
    user32.GetWindowRect(window, byref(whole))
    drawn = attribute(window, 9, wintypes.RECT(whole.left, whole.top, whole.right, whole.bottom))
    if user32.IsZoomed(window):  # its edge is outside the area it fills
        area = work_area()
        drawn.left, drawn.top = max(drawn.left, area.left), max(drawn.top, area.top)
        drawn.right, drawn.bottom = min(drawn.right, area.right), min(drawn.bottom, area.bottom)
    return [[r.left, r.top, r.right - r.left, r.bottom - r.top] for r in (whole, drawn)]


def program_of(pid):
    process = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    held, length = ctypes.create_unicode_buffer(1024), DWORD(1024)
    kernel32.QueryFullProcessImageNameW(process, 0, held, byref(length))
    kernel32.CloseHandle(process)
    return held.value.replace("\\", "/")


def of_application(window):
    style, more = (user32.GetWindowLongW(window, number) for number in (-16, -20))
    tool, on_taskbar, title_bar = more & 0x80, more & 0x40000, style & 0xC00000 == 0xC00000
    owned = user32.GetWindow(window, 4)
    return (
        user32.IsWindowVisible(window)
        and (on_taskbar or not tool)
        and (title_bar or not owned)  # a dialog, and no menu or bubble
        and text(user32.GetClassNameW, window) not in NO_APPLICATION
    )


def windows():
    numbers = []
    user32.EnumWindows(VISIT(lambda window, _: numbers.append(window) or True), 0)
    names = {
        one["program"].replace("\\", "/").lower(): name
        for name, one in applications().items()
        if one["program"]
    }
    found = []
    for number in filter(of_application, numbers):
        pid = DWORD()
        user32.GetWindowThreadProcessId(number, byref(pid))
        program = program_of(pid.value)
        hidden = attribute(number, 14, DWORD()).value  # on another desktop, or put to sleep
        found.append({
            "id": number,
            "pid": pid.value,
            "app": names.get(program.lower(), Path(program).stem),
            "program": program,
            "title": text(user32.GetWindowTextW, number),
            "visible": not hidden and not user32.IsIconic(number),
            "at": outline(number)[1],
        })  # fmt: skip
    return found


def visible():
    return [one["id"] for one in windows() if one["visible"]]


def still_open(numbers):
    return [n for n in numbers if user32.IsWindow(n) and user32.IsWindowVisible(n)]


def show(wanted):
    """Open one window as it is written, and return its id."""
    app, at = wanted["app"], wanted["at"]
    before = {one["id"] for one in windows()}

    def fresh():
        return next((one for one in windows() if one["id"] not in before), None)

    start(wanted)
    wait_for(f"window of {app}", 30, fresh)
    if wanted["title"]:
        named = f"window {wanted['title']} of {app}"
        wait_for(named, 30, lambda: (one := fresh()) and wanted["title"] in one["title"])

    def placed():
        number, area = fresh()["id"], work_area()
        if at == [area.left, area.top, area.right - area.left, area.bottom - area.top]:
            user32.ShowWindow(number, 3)  # maximised, as the window's button does it
        else:
            user32.ShowWindow(number, 1)
            whole, drawn = outline(number)
            there = [side + one - other for side, one, other in zip(at, whole, drawn)]
            user32.SetWindowPos(number, None, *there, 0x14)  # neither to the front nor to the back
        return all(abs(a - b) <= 2 for a, b in zip(outline(number)[1], at))

    if at:
        wait_for(f"place for {app}", 10, placed)
    number = fresh()["id"]
    if wanted["minimised"]:
        user32.ShowWindow(number, 7)
        wait_for(f"{app} in the taskbar", 10, lambda: number not in visible())
    return number


def stays_on_top(window):
    """Whether it lies over all others, whichever is in front, as the bar of a product does."""
    return user32.GetWindowLongW(window, -20) & 0x8


def to_front(number):
    def in_front():
        # Windows lets only the program the last input came from do this: a movement of the mouse by nothing.
        user32.mouse_event(1, 0, 0, 0, 0)
        user32.SetForegroundWindow(number)
        time.sleep(0.1)
        first = next((one for one in visible() if one == number or not stays_on_top(one)), None)
        return user32.GetForegroundWindow() == number and first == number

    def seen():
        there = ", ".join(f"{one['app']} {one['title']!r}" for one in windows() if one["visible"])
        return f": from front to back there are {there}"

    wait_for(f"window {number} in front", 10, in_front, seen)


def open_all(wanted):
    opened = [show(one) for one in wanted]
    # An application that was still starting comes forward later: the order is made once all are there.
    for number, one in zip(opened, wanted):
        if not one["minimised"]:
            to_front(number)
    return opened


# ---- the machine -------------------------------------------------------------------------------------
def ready():
    """Windows is at work with all its processors after its start. Until most of their time has been free
    for four seconds, or for a minute at most."""
    wait_for("desktop", 120, lambda: user32.FindWindowW("Shell_TrayWnd", None))

    def times():
        idle, system, user = (ctypes.c_ulonglong() for _ in range(3))
        kernel32.GetSystemTimes(byref(idle), byref(system), byref(user))
        return idle.value, system.value + user.value  # the system's has the idle time in it

    calm, before = 0, times()
    for _ in range(30):
        time.sleep(2)
        now = times()
        free = (now[0] - before[0]) / max(1, now[1] - before[1])
        calm, before = calm + 1 if free > 0.8 else 0, now
        if calm == 2:
            return


class RawDevice(ctypes.Structure):
    _fields_ = [
        ("page", wintypes.USHORT),
        ("usage", wintypes.USHORT),
        ("flags", DWORD),
        ("target", HWND),
    ]


def presses():
    """What Windows itself hears of the mouse and the keyboard, whether a hand or a program makes it."""
    user32.CreateWindowExW.restype = HWND
    user32.CreateWindowExW.argtypes = [
        DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, DWORD, *[ctypes.c_int] * 4,
        HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]  # fmt: skip
    # One that is never seen and only gets messages (HWND_MESSAGE), also while others have the focus.
    window = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, HWND(-3), None, None, None)
    devices = (RawDevice * 2)(*(RawDevice(1, usage, 0x100, window) for usage in (2, 6)))
    if not user32.RegisterRawInputDevices(devices, 2, ctypes.sizeof(RawDevice)):
        raise ctypes.WinError(ctypes.get_last_error())
    user32.GetRawInputData.argtypes = [
        wintypes.LPARAM, wintypes.UINT, wintypes.LPVOID, ctypes.POINTER(wintypes.UINT), wintypes.UINT,
    ]  # fmt: skip
    print("begun", flush=True)
    message, held = wintypes.MSG(), ctypes.create_string_buffer(1024)
    while user32.GetMessageW(byref(message), None, 0, 0) > 0:
        if message.message != 0xFF:  # WM_INPUT
            continue
        length = wintypes.UINT(len(held))
        user32.GetRawInputData(message.lParam, 0x10000003, held, byref(length), 24)
        about = held.raw
        # Behind a header of 24 bytes, whose first number is 0 for the mouse and 1 for the keyboard.
        if about[0] == 0:
            buttons = int.from_bytes(about[28:30], "little")
            down = sum(bool(buttons & one) for one in (0x1, 0x4, 0x10, 0x40, 0x100))
            for _ in range(down):
                print("click", flush=True)
            if buttons & 0xC00:
                print("wheel", flush=True)
        elif about[0] == 1 and not about[26] & 1:
            print("key", flush=True)


ALONE = {
    "ready": ready, "applications": note_applications, "windows": windows, "presses": presses
}  # fmt: skip
ABOUT = {"start": lambda wanted: start(*wanted), "open": open_all, "still-open": still_open}
what = sys.argv[1]
answer = ALONE[what]() if what in ALONE else ABOUT[what](json.load(sys.stdin))
if answer is not None:
    print(json.dumps(answer))
