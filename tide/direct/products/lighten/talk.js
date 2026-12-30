// talk.js down|up: press Lighten's talk key, Control-Shift-Space, or let it go.
ObjC.import("CoreGraphics");

const CONTROL = 59, SHIFT = 56, SPACE = 49;

function key(code, down, flags) {
  const event = $.CGEventCreateKeyboardEvent($(), code, down);
  $.CGEventSetFlags(event, flags);
  $.CGEventPost($.kCGHIDEventTap, event);
}

function run([way]) {
  const control = $.kCGEventFlagMaskControl, both = control | $.kCGEventFlagMaskShift;
  if (way === "down") {
    key(CONTROL, true, control);
    key(SHIFT, true, both);
    key(SPACE, true, both);
  } else {
    key(SPACE, false, both);
    key(SHIFT, false, control);
    key(CONTROL, false, 0);
  }
}
