// talk.js down|up: press StarDive's talk key, Control-Space, or let it go.
ObjC.import("CoreGraphics");

const CONTROL = 59, SPACE = 49;

function key(code, down, flags) {
  const event = $.CGEventCreateKeyboardEvent($(), code, down);
  $.CGEventSetFlags(event, flags);
  $.CGEventPost($.kCGHIDEventTap, event);
}

function run([way]) {
  const control = $.kCGEventFlagMaskControl;
  if (way === "down") {
    key(CONTROL, true, control);
    key(SPACE, true, control);
  } else {
    key(SPACE, false, control);
    key(CONTROL, false, 0);
  }
}
