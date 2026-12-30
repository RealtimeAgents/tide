// control.js ready | task: wait until Open Voice Cursor takes tasks, or give it the task and wait for its end.
//
// It has no way in for other programs. So the sentence goes into the text field of its window, through
// the accessibility interface: no mouse, no keyboard, no clipboard, and the application in front stays
// there. The window hides itself when a session starts and is used while it is hidden. What became of
// a task stands in the recordings the application makes.
ObjC.import("AppKit");
ObjC.import("ApplicationServices");
ObjC.import("stdlib");
for (const [name, type] of Object.entries({
  AXUIElementCreateApplication: ["id", ["int"]],
  AXUIElementCopyAttributeValue: ["int", ["id", "id", "id *"]],
  AXUIElementSetAttributeValue: ["int", ["id", "id", "id"]],
  AXUIElementPerformAction: ["int", ["id", "id"]],
})) ObjC.bindFunction(name, type);

const here = Application.currentApplication();
here.includeStandardAdditions = true;
const shell = (command) => here.doShellScript(command, { alteringLineEndings: false }).trim();

// Whether `done` comes true within `seconds`. It fails while the application starts, a window changes
// or a file is being written.
function wait(seconds, done) {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; delay(0.2)) {
    try { if (done()) return true; } catch (error) { continue; }
  }
  return false;
}

function application() {
  const id = "io.github.withalignai.openvoicecursor";
  const running = $.NSRunningApplication.runningApplicationsWithBundleIdentifier(id).firstObject;
  return $.AXUIElementCreateApplication(running.processIdentifier);
}

function attribute(element, name) {
  const value = Ref();
  return $.AXUIElementCopyAttributeValue(element, $(name), value) === 0 ? value[0] : null;
}

function elements(element, name) {
  const list = attribute(element, name);
  return list ? Array.from({ length: list.count }, (_, i) => list.objectAtIndex(i)) : [];
}

function text(element, name) {
  const value = attribute(element, name);
  return value ? ObjC.unwrap(value) : null;
}

const windows = () => elements(application(), "AXWindows");
const labels = (element) => ["AXTitle", "AXDescription", "AXPlaceholderValue"].map((name) => text(element, name));

// The first of `within`, or of what they hold, that has this role and label.
function find(role, label, within = windows()) {
  for (const element of within) {
    if (text(element, "AXRole") === role && labels(element).includes(label)) return element;
    const inside = find(role, label, elements(element, "AXChildren"));
    if (inside) return inside;
  }
  return null;
}

function press(role, label, within = windows()) {
  const element = find(role, label, within);
  return element !== null && $.AXUIElementPerformAction(element, $("AXPress")) === 0;
}

// Everything its windows say, which is where it tells what is wrong.
const words = (within = windows()) => within.flatMap((element) => [
  ...(text(element, "AXRole") === "AXStaticText" ? [text(element, "AXValue")] : []),
  ...words(elements(element, "AXChildren")),
]);

function fail(what) {
  throw new Error(what + ": " + words().join(" | "));
}

const menu = (item) => press("AXMenuItem", item, [attribute(application(), "AXExtrasMenuBar")].filter(Boolean));

function ready() {
  // Its first session tries the model with a test picture, and none starts without the permissions. So
  // one is started here, from its menu in the menu bar, and ended: the first sentence starts another.
  // The small panel it shows meanwhile is not in its list of windows, but the hidden window tells.
  if (!wait(60, () => menu("Type a Request"))) fail("Open Voice Cursor shows no menu");
  if (!wait(90, () => words().includes("Typing, microphone off"))) fail("Open Voice Cursor starts no session");
  if (!wait(10, () => menu("End Session"))) fail("Open Voice Cursor does not end its session");
  if (!wait(10, () => words().includes("Microphone off"))) fail("Open Voice Cursor does not end its session");
  return "ready";
}

const recordings = "/logs/agent/open-voice-cursor";
const taken = () => Number(shell(`cat ${recordings}/*/events.jsonl | grep -c '"event":"typed"' || true`));
const tasks = () => shell(`find ${recordings} -name 'task-*.json'`).split("\n");
const plain = (said) => said.trim().split(/\s+/).join(" ");

// What `send` returns. When the sentence does not arrive, this ends with 75, by which tide knows that it says
// nothing of the product; one that has quit failed by itself.
function handOver(send) {
  try { return send(); } catch (error) {
    if (!Number($.NSRunningApplication.runningApplicationsWithBundleIdentifier("io.github.withalignai.openvoicecursor").count)) throw error;
    console.log(error.message);
    $.exit(75);
  }
}

function send(sentence) {
  const before = taken();
  const field = find("AXTextField", "Type your request to start");
  if (!field) fail("Open Voice Cursor shows no text field");
  $.AXUIElementSetAttributeValue(field, $("AXFocused"), $(true));
  // It takes the place of whatever is still there.
  $.AXUIElementSetAttributeValue(field, $("AXValue"), $(sentence));
  if (!wait(5, () => text(field, "AXValue") === sentence)) fail("The text field does not hold the sentence");
  $.AXUIElementPerformAction(field, $("AXConfirm"));
  if (!wait(60, () => taken() > before)) fail("Open Voice Cursor did not take the sentence");
}

function task(sentence) {
  const earlier = tasks();
  handOver(() => send(sentence));
  // A task is written down when it has ended, with all that was said for it: a sentence that came while
  // it worked on another belongs to that one's task.
  let mine;
  wait(Infinity, () => {
    mine = tasks().filter((file) => !earlier.includes(file)).map((file) => JSON.parse(shell(`cat ${file}`)))
      .find(({ said }) => plain(said).includes(plain(sentence)));
    return mine;
  });
  const { said, state, note, seconds, spent } = mine;
  return JSON.stringify({ said, state, note, seconds, spent });
}

function run([what]) {
  if (what === "ready") return ready();
  return task(ObjC.unwrap($.NSProcessInfo.processInfo.environment.objectForKey("TIDE_INSTRUCTION")));
}
