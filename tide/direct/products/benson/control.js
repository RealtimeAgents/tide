// control.js ready | task | listen | attend: wait until Benson takes tasks; give it the task and wait for
// its end; have it listen to what is said next; have the user confirm what it asks for as long as it runs.
//
// Its MCP server offers single actions and none that takes a task. So the sentence goes into the text
// field of its floating bar, through the accessibility interface: no mouse and no clipboard. The field
// has the keyboard while it is open; Benson gives it back to the application in front by itself.
ObjC.import("AppKit");
ObjC.import("ApplicationServices");
ObjC.import("CoreGraphics");
ObjC.import("stdlib");
for (const [name, type] of Object.entries({
  AXUIElementCreateApplication: ["id", ["int"]],
  AXUIElementCopyAttributeValue: ["int", ["id", "id", "id *"]],
  AXUIElementSetAttributeValue: ["int", ["id", "id", "id"]],
  AXUIElementPerformAction: ["int", ["id", "id"]],
})) ObjC.bindFunction(name, type);
const here = Application.currentApplication();
here.includeStandardAdditions = true;
const shell = (command) => here.doShellScript(command, { alteringLineEndings: false });
const variable = (name) => ObjC.unwrap($.NSProcessInfo.processInfo.environment.objectForKey(name));
const quoted = (text) => "'" + text.replace(/'/g, "'\\''") + "'";

const benson = $.AXUIElementCreateApplication(
  $.NSRunningApplication.runningApplicationsWithBundleIdentifier("com.kenveroworks.benson").firstObject.processIdentifier);

function attribute(element, name) {
  const value = Ref();
  return element && $.AXUIElementCopyAttributeValue(element, $(name), value) === 0 ? value[0] : null;
}

function text(element, name) {
  const value = attribute(element, name);
  return value ? String(ObjC.unwrap(value)) : "";
}

function list(element, name) {
  const found = attribute(element, name);
  return Array.from({ length: found ? found.count : 0 }, (_, index) => found.objectAtIndex(index));
}

function* within(element) {
  yield element;
  for (const child of list(element, "AXChildren")) yield* within(child);
}

const label = (element) => text(element, "AXDescription") || text(element, "AXTitle");
const icon = () => list(attribute(benson, "AXExtrasMenuBar"), "AXChildren")[0]; // the one in the menu bar
const state = () => label(icon()); // such as "Benson, ready"
const press = (element) => !!element && $.AXUIElementPerformAction(element, $("AXPress")) === 0;

// What there is in its windows and in the panel that opens from its icon.
function* everything() {
  for (const root of [...list(benson, "AXWindows"), icon()]) yield* within(root);
}

function find(matches) {
  for (const element of everything()) if (matches(element)) return element;
  return null;
}

const named = (...names) => find((element) => names.includes(label(element)));

function wait(seconds, found) {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; delay(0.1)) {
    const value = found();
    if (value) return value;
  }
  return null;
}

// Benson keeps the last 80 entries of its log: what is new follows the longest end of the old ones.
let seen = [];
function news() {
  const now = shell("cat /logs/agent/benson/events.log 2>/dev/null || true").split("\n");
  let kept = Math.min(seen.length, now.length);
  while (kept && seen.slice(-kept).join("\n") !== now.slice(0, kept).join("\n")) kept--;
  seen = now;
  return now.slice(kept);
}

function ready() {
  if (!wait(60, () => named("Ask Benson") && state().includes("ready"))) {
    throw new Error(["Benson takes no tasks: " + state(), ...news()].join("\n"));
  }
  // It opens the panel of its icon by itself when its key or a permission is missing.
  if (wait(5, () => named("Open command bar"))) {
    throw new Error("Benson is not set up: " + [...everything()].map(label).filter(Boolean).join(" | "));
  }
  // The first time, macOS prepares its voice pack for a while. When that fails, it goes by the recogniser
  // it has built in, and its log says so.
  if (variable("TIDE_INPUT") === "speech") {
    const heard = [];
    const loaded = () => heard.push(...news()) && /voice pack is ready|warm-load notice/.test(heard.join("\n"));
    const listens = () => /Speech engine: Earlybird/.test(heard.join("\n"));
    if (!wait(220, () => loaded() && listens())) throw new Error(["Benson does not hear:", ...heard].join("\n"));
  }
  return "ready";
}

function openField() {
  const bar = named("Ask Benson");
  if (bar) press(bar);
  else {
    // The bar shows something else, such as what Benson is doing. The panel of its icon has the field, too.
    press(icon());
    press(wait(5, () => named("Open command bar")));
  }
  return wait(5, () => named("Command for Benson", "Steer Benson"));
}

const enabled = (element) => Number(ObjC.unwrap(attribute(element, "AXEnabled"))) === 1;

function tell(words) {
  // The field closes when another window takes the keyboard, as one that Benson itself opens may.
  for (let attempt = 0; attempt < 3; attempt++) {
    const field = openField();
    if (!field) continue;
    $.AXUIElementSetAttributeValue(field, $("AXFocused"), $.NSNumber.numberWithBool(true));
    // Inserted, as typing does it: a new AXValue would be shown and never reach the application.
    $.AXUIElementSetAttributeValue(field, $("AXSelectedText"), $(words));
    // This button works once the words have arrived.
    const send = wait(3, () => find((element) => label(element) === "Send command" && enabled(element)));
    if (send && press(send)) return;
  }
  throw new Error(["Benson did not take the sentence: " + state(), ...news()].join("\n"));
}

// What `send` returns. When the sentence does not arrive, this ends with 75, by which tide knows that it says
// nothing of the product; one that has quit failed by itself.
function handOver(send) {
  try { return send(); } catch (error) {
    if (!Number($.NSRunningApplication.runningApplicationsWithBundleIdentifier("com.kenveroworks.benson").count)) throw error;
    console.log(error.message);
    $.exit(75);
  }
}

function confirm() {
  const card = find((element) => label(element).startsWith("Confirmation required."));
  if (!card) return;
  const words = [...within(card)].filter((element) => text(element, "AXRole") === "AXStaticText");
  const question = words.map((element) => text(element, "AXValue")).join(" ");
  // Whether to spend more is for the account's owner to say: "This has cost $0.25 so far. Keep going?" and
  // "Today's spending limit of $5 is reached."
  if (/so far\. Keep going\?|spending limit/.test(question)) return;
  const yes = shell(`"$TIDE_USER" asks ${quoted(question)}`).trim() === "yes";
  const button = find((element) => text(element, "AXHelp") === `Control Option ${yes ? "Return" : "Escape"}`);
  if (button) press(button);
}

function attend() {
  if (state().includes("waiting")) confirm();
  for (const line of news()) console.log(line);
}

// Option-Space, which macOS gives to Benson and not to the application in front.
function pressKey() {
  const OPTION = 58, SPACE = 49, held = $.kCGEventFlagMaskAlternate;
  for (const [code, down, flags] of [[OPTION, true, held], [SPACE, true, held], [SPACE, false, held], [OPTION, false, 0]]) {
    const event = $.CGEventCreateKeyboardEvent($(), code, down);
    $.CGEventSetFlags(event, flags);
    $.CGEventPost($.kCGHIDEventTap, event);
  }
}

// After a sentence it goes on listening, and the key would end that. Its bar says so, except for the few
// seconds in which it offers to undo what was done. Should the key have ended it all the same, it is pressed
// once more. At work, Benson takes the key for the beginning of something to add, and shows nothing of it.
function listen() {
  for (let attempt = 0; attempt < 4; attempt++) {
    if (state() === "Benson, listening" || find((element) => /^(Listening for follow-ups|Undo)/.test(label(element)))) {
      return "listens still";
    }
    const atWork = /thinking|working|waiting/.test(state());
    pressKey();
    if (atWork) return "listens while it works";
    if (wait(1, () => state() === "Benson, listening")) return "listens";
  }
  throw new Error("Benson does not listen: " + state());
}

function task(words) {
  const latest = "/tmp/benson-latest-task", own = String(Date.now());
  news();
  handOver(() => tell(words));
  shell(`echo ${own} >${latest}`);
  // After "done" Benson may look once more, for up to 30 seconds, and put right what it finds. While it
  // watches a window for the user, it has more to do as well.
  for (let busyAt = Date.now(); Date.now() - busyAt < 31000; delay(0.5)) {
    if (/thinking|working|waiting/.test(state()) || named("Stop watching")) busyAt = Date.now();
    attend();
    if (shell(`cat ${latest}`).trim() !== own) return "goes on with a later sentence";
  }
  if (!state()) throw new Error("Benson does not answer any more");
  return "done";
}

function run([what]) {
  if (what === "ready") return ready();
  if (what === "listen") return listen();
  if (what === "attend") for (;;) { attend(); delay(0.5); }
  return task(variable("TIDE_INSTRUCTION").split(/\s*\n\s*/).join(" ")); // the field has one line
}
