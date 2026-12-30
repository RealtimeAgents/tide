// talk.js down|up: press Wingsuit's talk key, Control-Option-Space, or let it go.
ObjC.import("CoreGraphics");

const CONTROL = 59, OPTION = 58, SPACE = 49;

function key(code, down, flags) {
  const event = $.CGEventCreateKeyboardEvent($(), code, down);
  $.CGEventSetFlags(event, flags);
  $.CGEventPost($.kCGHIDEventTap, event);
}

function run([way]) {
  const control = $.kCGEventFlagMaskControl, both = control | $.kCGEventFlagMaskAlternate;
  if (way === "down") {
    key(CONTROL, true, control);
    key(OPTION, true, both);
    key(SPACE, true, both);
  } else {
    key(SPACE, false, both);
    key(OPTION, false, control);
    key(CONTROL, false, 0);
  }
}
