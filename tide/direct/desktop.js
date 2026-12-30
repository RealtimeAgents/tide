// Runs in the guest: osascript -l JavaScript desktop.js '{"open": [WINDOW...]}' or '{"states": [ID...]}' or '{}'.
// WINDOW: a window of desktop.yaml (desktop.py). Opens them one after the other, so
// that the last is in front, and prints the windows there are, the front one first:
// [{id, pid, app, program, title, visible, at}], where program is the path of what runs; and the states of
// the windows ID (states). It needs the accessibility and screen permissions and System Events (image.py).
ObjC.import("AppKit");
ObjC.import("CoreGraphics");
const events = Application("System Events"), here = Application.currentApplication();
here.includeStandardAdditions = true;
const quoted = (text) => "'" + text.replace(/'/g, "'\\''") + "'";

function program(pid) {
  const app = $.NSRunningApplication.runningApplicationWithProcessIdentifier(pid);
  return app.isNil() ? "" : ObjC.unwrap(app.executableURL.path) || "";
}

function windows() {
  const list = (option) => ObjC.deepUnwrap(ObjC.castRefToObject(
    $.CGWindowListCopyWindowInfo(option | $.kCGWindowListExcludeDesktopElements, 0)));
  // Only the list of what is on the screen is sure to go from front to back.
  const shown = list($.kCGWindowListOptionOnScreenOnly), ids = new Set(shown.map((one) => one.kCGWindowNumber));
  return shown.concat(list($.kCGWindowListOptionAll).filter((one) => !ids.has(one.kCGWindowNumber)))
    // Layer 0 holds the documents; the menu bar, the Dock and what applications hide lie elsewhere.
    .filter((one) => one.kCGWindowLayer === 0 && one.kCGWindowBounds.Height > 60 && one.kCGWindowAlpha > 0)
    .map((one) => ({ id: one.kCGWindowNumber, pid: one.kCGWindowOwnerPID, app: one.kCGWindowOwnerName,
      program: program(one.kCGWindowOwnerPID), title: one.kCGWindowName || "", visible: !!one.kCGWindowIsOnscreen,
      at: ["X", "Y", "Width", "Height"].map((side) => Math.round(one.kCGWindowBounds[side])) }));
}

// What tells whether a window that is not on the screen is still open, for those of ``ids`` that macOS lists: whether
// it is ordered in, as one on another Space is; whether its application's accessibility list has it, as it has a
// minimised or a hidden one and none on another Space; and how many Spaces it is on. macOS has no public function for
// the first, the last and a window's number in the accessibility list.
function states(ids) {
  ObjC.import("ApplicationServices");
  for (const [name, type] of Object.entries({
    CGSMainConnectionID: ["int", []], CGSWindowIsOrderedIn: ["int", ["int", "int", "int *"]],
    CGSCopySpacesForWindows: ["id", ["int", "int", "id"]], AXUIElementCreateApplication: ["id", ["int"]],
    AXUIElementCopyAttributeValue: ["int", ["id", "id", "id *"]], _AXUIElementGetWindow: ["int", ["id", "int *"]],
  })) ObjC.bindFunction(name, type);
  const connection = $.CGSMainConnectionID(), given = (call) => { const value = Ref(); call(value); return value[0]; };
  const accessible = (pid) => {
    const list = given((to) => $.AXUIElementCopyAttributeValue($.AXUIElementCreateApplication(pid), $("AXWindows"), to));
    return Array.from({ length: list.count }, (_, i) => given((to) => $._AXUIElementGetWindow(list.objectAtIndex(i), to)));
  };
  return windows().filter((one) => ids.includes(one.id)).map(({ id, pid }) => ({
    id, ordered_in: !!(given((to) => $.CGSWindowIsOrderedIn(connection, id, to)) & 255), // it writes one byte
    accessible: accessible(pid).includes(id), spaces: Number($.CGSCopySpacesForWindows(connection, 7, $([id])).count), // 7: of any kind
  }));
}

function waitFor(what, seconds, found) {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; delay(0.1)) {
    let value;
    try { value = found(); } catch (error) { value = null; }
    if (value) return value;
  }
  throw new Error("No " + what + " after " + seconds + " s");
}

const near = (one, other) => one.every((side, index) => Math.abs(side - other[index]) <= 2);
const place = (pane) => pane.position().concat(pane.size());

// Whether the window is the front one, or has nothing over it but a sheet of its own, as the welcome of an application
// that is started for the first time. macOS lists a sheet as one more window; its application does not.
function leads(id, process) {
  const shown = windows().filter((one) => one.visible), front = shown[0], own = shown.find((one) => one.id === id);
  if (!own || front.id === id) return !!own;
  const [x, y, width, height] = front.at, [left, top, wide, high] = own.at;
  return front.pid === own.pid && x >= left && y >= top && x + width <= left + wide && y + height <= top + high
    && !process.windows().some((pane) => near(place(pane), front.at));
}

function start({ app, open, script, arguments: words, environment }) {
  if (script) return here.runScript(script, { in: "AppleScript" });
  let command = "open -a " + quoted(app);
  for (const [name, value] of Object.entries(environment)) command += " --env " + quoted(name + "=" + value);
  // An application that runs already gets words only from a second start, which hands them over and ends.
  if (words.length) return here.doShellScript(command + " -n --args " + words.concat(open || []).map(quoted).join(" "));
  here.doShellScript(command + (open ? " " + quoted(open) : ""));
}

function show(wanted) {
  const { app, title, at, minimised } = wanted;
  // Those on the screen: an application may have made its next window already and keep it hidden.
  const before = new Set(windows().filter((one) => one.visible).map((one) => one.id));
  start(wanted);
  const fresh = () => windows().find((one) => one.visible && !before.has(one.id));
  const pid = waitFor("window of " + app, 30, fresh).pid;
  // Both are asked for anew each time: some applications show a first window and replace it at once, or have
  // another beside the one that is meant.
  const process = events.processes.whose({ unixId: pid })[0];
  const pane = () => title && process.windows().find((one) => (one.name() || "").includes(title)) || process.windows[0];
  const own = () => {
    const there = place(pane());
    return windows().find((one) => one.visible && !before.has(one.id) && one.pid === pid && near(one.at, there));
  };
  if (at) {
    waitFor("place for " + app, 10, () => {
      // The size first: a tall window that is moved down reaches past the screen, and is then never made as small
      // as it should be. And once more, as it may have had no room for it where it stood.
      pane().size = at.slice(2);
      pane().position = at.slice(0, 2);
      pane().size = at.slice(2);
      return near(own().at, at);
    });
  }
  if (title) waitFor("window " + title + " of " + app, 30, () => pane().name().includes(title));
  // An application that is still starting would come forward later, over the next one. One that was
  // started without a window may take the front meanwhile; it is taken back.
  const since = Date.now();
  waitFor(app + " in front", 10, () => {
    if (process.frontmost()) return leads(own().id, process);
    if (Date.now() - since > 2000) process.frontmost = true;
  });
  const id = waitFor("window of " + app, 10, () => own().id);
  if (minimised) {
    // Once in a while the Dock does not take it: the window stays on the screen, and its application holds it
    // for minimised. It has to come back first, then.
    const put = (value) => { pane().attributes.byName("AXMinimized").value = value; };
    let asked = 0;
    waitFor(app + " in the Dock", 20, () => {
      if (!windows().find((one) => one.id === id).visible) return true;
      if (Date.now() - asked < 3000) return false;
      if (asked) { put(false); delay(1); }
      put(true);
      asked = Date.now();
    });
  }
  return id;
}

// Bring one window to the front, and no other of its application.
function raise(id) {
  const { app, pid, at } = windows().find((one) => one.id === id), process = events.processes.whose({ unixId: pid })[0];
  waitFor(app + " in front", 10, () => {
    process.windows().find((pane) => near(place(pane), at)).actions.byName("AXRaise").perform();
    // "frontmost" of System Events would bring all of the application's windows.
    $.NSRunningApplication.runningApplicationWithProcessIdentifier(pid).activateWithOptions(0);
    delay(0.1);
    return leads(id, process);
  });
}

function run([text]) {
  const job = JSON.parse(text), wanted = job.open || [], opened = wanted.map(show);
  // An application that opens another window brings its last one forward with it, so the order is
  // made once all are there.
  opened.filter((id, index) => !wanted[index].minimised).forEach(raise);
  return JSON.stringify({ opened, windows: windows(), states: job.states && states(job.states) });
}
