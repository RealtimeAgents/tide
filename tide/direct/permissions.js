// Runs in the guest: osascript -l JavaScript permissions.js SECONDS. Without end, it allows what macOS asks the user in a
// window of its own, such as “Agent S” wants access to control “System Events”, SECONDS after it asked. A line of JSON
// tells of each: {"asked": its words}, and once the window has gone {"gone": its words, "allowed": whether by this}.
// It needs the accessibility permission (image.py).
const REFUSE = /^Don.t Allow$/;

// What to tell and which to press, by the `windows` there are at `now`, each its words and its buttons. `seen` is kept
// from one look to the next. Another button than these two needs more than a click: System Settings, or a password.
function due(seen, windows, now, waits) {
  const tell = [], press = [];
  for (const { words, buttons } of windows) {
    if (!seen.has(words)) {
      seen.set(words, { since: now, pressed: false });
      tell.push({ asked: words });
    }
    const one = seen.get(words);
    if (now - one.since >= waits && buttons.includes("Allow") && buttons.some((name) => REFUSE.test(name))) {
      one.pressed = true;
      press.push(words);
    }
  }
  for (const [words, { pressed }] of [...seen]) {
    if (windows.some((window) => window.words === words)) continue;
    seen.delete(words);
    tell.push({ gone: words, allowed: pressed });
  }
  return { tell, press };
}

// ---- on the Mac
ObjC.import("AppKit");
ObjC.import("ApplicationServices");
for (const [name, type] of Object.entries({
  AXUIElementCreateApplication: ["id", ["int"]],
  AXUIElementCopyAttributeValue: ["int", ["id", "id", "id *"]],
  AXUIElementPerformAction: ["int", ["id", "id"]],
})) ObjC.bindFunction(name, type);

function get(element, name) {
  const to = Ref();
  return $.AXUIElementCopyAttributeValue(element, $(name), to) === 0 ? to[0] : null;
}

function text(element, name) {
  const value = get(element, name);
  return value ? String(ObjC.unwrap(value)) : "";
}

function list(element, name) {
  const found = get(element, name);
  return Array.from({ length: found ? found.count : 0 }, (_, i) => found.objectAtIndex(i));
}

const within = (element) => [element, ...list(element, "AXChildren").flatMap(within)];
const those = (elements, role) => elements.filter((element) => text(element, "AXRole") === role);

// The programs of macOS whose windows ask for something: one for what a click on Allow settles, one for the screen and the
// accessibility, one for passwords. Each runs only while it has a window.
const ASK = ["com.apple.UserNotificationCenter", "com.apple.accessibility.universalAccessAuthWarn", "com.apple.SecurityAgent"];

function windows() {
  return ASK.flatMap((name) => {
    const running = $.NSRunningApplication.runningApplicationsWithBundleIdentifier(name);
    if (!Number(running.count)) return [];
    return list($.AXUIElementCreateApplication(running.objectAtIndex(0).processIdentifier), "AXWindows");
  }).map((window) => {
    const elements = within(window), buttons = those(elements, "AXButton");
    const words = those(elements, "AXStaticText").map((one) => text(one, "AXValue")).filter(Boolean).join(" ");
    return { words, buttons: buttons.map((one) => text(one, "AXTitle")), elements: buttons };
  }).filter(({ words }) => words);
}

function tell(what) {
  const line = $(JSON.stringify(what) + "\n").dataUsingEncoding($.NSUTF8StringEncoding);
  $.NSFileHandle.fileHandleWithStandardOutput.writeData(line);
}

function run([waits]) {
  for (const seen = new Map(); ; delay(0.2)) {
    try {
      const there = windows(), what = due(seen, there, Date.now() / 1000, Number(waits));
      what.tell.forEach(tell);
      for (const words of what.press) {
        const { buttons, elements } = there.find((one) => one.words === words);
        $.AXUIElementPerformAction(elements[buttons.indexOf("Allow")], $("AXPress"));
      }
    } catch (error) {
      // A window that closed while it was read: the next look is anew.
    }
  }
}
