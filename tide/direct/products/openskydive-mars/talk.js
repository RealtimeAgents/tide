// talk.js down|up: press OpenSkydive's talk key, the left Control key, or let it go. It is held and not
// tapped: a tap while a task runs ends the task.
ObjC.import("CoreGraphics");

const LEFT_CONTROL = 59;
const LEFT_ONE = 0x1; // a keyboard says so beside "Control", and OpenSkydive goes by it

function run([way]) {
  const down = way === "down";
  const event = $.CGEventCreateKeyboardEvent($(), LEFT_CONTROL, down);
  $.CGEventSetType(event, $.kCGEventFlagsChanged);
  $.CGEventSetFlags(event, down ? $.kCGEventFlagMaskControl | LEFT_ONE : 0);
  $.CGEventPost($.kCGHIDEventTap, event);
}
