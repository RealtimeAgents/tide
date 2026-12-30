"""Run in a guest: show the desktop of 1920x1080 points as sharp as its screen can, which is four pixels to each point
on a large one. macOS takes the size a virtual screen had before, so the guest has to be told; it is told for good, as
Settings does. A screen that is too small for this desktop stays as it is."""

import ctypes
from ctypes import c_int32, c_long, c_size_t, c_uint32, c_void_p

GRAPHICS = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
FOUNDATION = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
WANTED = (1920, 1080)
PERMANENTLY = 2


def function(library, name, result, *arguments):
    found = getattr(library, name)
    found.restype, found.argtypes = result, arguments
    return found


def constant(library, name):
    return ctypes.addressof(ctypes.c_char.in_dll(library, name))


dictionary = function(
    FOUNDATION, "CFDictionaryCreate", c_void_p,
    c_void_p, c_void_p, c_void_p, c_long, c_void_p, c_void_p,
)  # fmt: skip
count = function(FOUNDATION, "CFArrayGetCount", c_long, c_void_p)
item = function(FOUNDATION, "CFArrayGetValueAtIndex", c_void_p, c_void_p, c_long)
main_display = function(GRAPHICS, "CGMainDisplayID", c_uint32)
all_modes = function(GRAPHICS, "CGDisplayCopyAllDisplayModes", c_void_p, c_uint32, c_void_p)
sizes = [
    function(GRAPHICS, f"CGDisplayModeGet{side}", c_size_t, c_void_p)
    for side in ("Width", "Height", "PixelWidth", "PixelHeight")
]
begin = function(GRAPHICS, "CGBeginDisplayConfiguration", c_int32, c_void_p)
configure = function(
    GRAPHICS, "CGConfigureDisplayWithDisplayMode", c_int32, c_void_p, c_uint32, c_void_p, c_void_p
)
complete = function(GRAPHICS, "CGCompleteDisplayConfiguration", c_int32, c_void_p, c_uint32)

# Without this the list leaves out the modes with several pixels to a point.
key = c_void_p.in_dll(GRAPHICS, "kCGDisplayShowDuplicateLowResolutionModes")
true = c_void_p.in_dll(FOUNDATION, "kCFBooleanTrue")
options = dictionary(
    None, ctypes.byref(key), ctypes.byref(true), 1,
    constant(FOUNDATION, "kCFTypeDictionaryKeyCallBacks"),
    constant(FOUNDATION, "kCFTypeDictionaryValueCallBacks"),
)  # fmt: skip
display = main_display()
modes = all_modes(display, options)
sharpness = {
    pixels: found
    for found in (item(modes, index) for index in range(count(modes)))
    for width, height, pixels, _ in [[size(found) for size in sizes]]
    if (width, height) == WANTED
}
if not sharpness:
    raise SystemExit
mode = sharpness[max(sharpness)]
change = c_void_p()
failed = begin(ctypes.byref(change)) or configure(change, display, mode, None)
raise SystemExit(failed or complete(change, PERMANENTLY))
