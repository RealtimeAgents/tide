// control.js ready | say | end: wait until Agent S takes tasks, give it the sentence, wait for the end.
//
// Agent S has no way in for other programs. So the sentence goes into the text field of its window,
// through the accessibility interface: no mouse, no keyboard, no clipboard. What that field says while
// it is empty tells how Agent S stands. What was done and said is in the file it keeps its chats in.
ObjC.import("AppKit");
ObjC.import("ApplicationServices");
ObjC.import("stdlib");
for (const [name, type] of Object.entries({
  AXUIElementCreateApplication: ["id", ["int"]],
  AXUIElementCopyAttributeValue: ["int", ["id", "id", "id *"]],
  AXUIElementSetAttributeValue: ["int", ["id", "id", "id"]],
  AXUIElementPerformAction: ["int", ["id", "id"]],
})) ObjC.bindFunction(name, type);

function attribute(element, name) {
  const value = Ref();
  return $.AXUIElementCopyAttributeValue(element, $(name), value) === 0 ? value[0] : null;
}
const text = (element, name) => ObjC.unwrap(attribute(element, name)) || "";
function elements(element, name) {
  const list = attribute(element, name);
  return list ? Array.from({ length: list.count }, (_, i) => list.objectAtIndex(i)) : [];
}

// The first element in its window that `fits`. The other window it has, Agent Activity, floats over the
// applications it uses. The list of windows has only what is on the present Space, and a window in full
// screen has a Space of its own; the main window is named wherever it is.
function find(fits) {
  const app = $.NSRunningApplication.runningApplicationsWithBundleIdentifier("ai.simular.agent-s").firstObject;
  if (app.isNil()) throw new Error("Agent S does not run");
  const search = (some) => {
    for (const element of some) {
      const found = fits(element) ? element : search(elements(element, "AXChildren"));
      if (found) return found;
    }
    return null;
  };
  const own = $.AXUIElementCreateApplication(app.processIdentifier);
  const main = attribute(own, "AXMainWindow");
  const windows = [...(main ? [main] : []), ...elements(own, "AXWindows")];
  return search(windows.filter((window) => text(window, "AXTitle") === "Agent S").slice(0, 1));
}

const field = () => find((element) => text(element, "AXPlaceholderValue"));
const state = () => {
  const shown = field();
  return shown ? text(shown, "AXPlaceholderValue") : "";
};
// Its agent may have closed the window, too.
const works = () => /^($|Steer the current turn|Queue a follow-up|Stopping)/.test(state());

// The button with one of these names, if there is one that can be pressed.
const button = (...names) =>
  find((element) => names.includes(text(element, "AXHelp")) && text(element, "AXEnabled"));
const press = (element) => $.AXUIElementPerformAction(element, $("AXPress"));

// Whether `done` comes true within `seconds`. It fails while Agent S is starting.
function wait(seconds, done) {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; delay(0.1)) {
    try { if (done()) return true; } catch (error) { continue; }
  }
  return false;
}

function ready() {
  // Until then the field names what is missing, such as a sign-in or a permission.
  if (wait(90, () => state().startsWith("Ask "))) return "ready";
  throw new Error("Agent S takes no tasks: " + (state() || "it shows no text field"));
}

// What `send` returns. When the sentence does not arrive, this ends with 75, by which tide knows that it says
// nothing of the product; one that has quit failed by itself.
function handOver(send) {
  try { return send(); } catch (error) {
    if (!Number($.NSRunningApplication.runningApplicationsWithBundleIdentifier("ai.simular.agent-s").count)) throw error;
    console.log(error.message);
    $.exit(75);
  }
}

function say(words) {
  if (!wait(10, field)) throw new Error("Agent S shows no text field");
  $.AXUIElementSetAttributeValue(field(), $("AXFocused"), $(true));
  // Inserted, as typing does it: a new AXValue would be shown and never reach the application.
  $.AXUIElementSetAttributeValue(field(), $("AXSelectedText"), $(words));
  // While it holds a sentence that is not sent, its button has one of these names and can be pressed. Only
  // that tells whether it was taken: macOS can call a press failed that Agent S has obeyed.
  const unsent = () => button("Send", "Steer the current turn", "Queue follow-up");
  let send;
  if (!wait(10, () => (send = unsent()))) throw new Error("The sentence did not reach Agent S: " + state());
  press(send);
  if (!wait(10, () => field() && !unsent())) throw new Error("Agent S did not take the sentence: " + state());
}

function end(words) {
  // When Agent S fails with what it was doing, it holds back a sentence that came meanwhile, until
  // somebody presses a button.
  for (let held; works() || (held = button("Send the first queued follow-up")); delay(0.5)) if (held) press(held);

  const file = $("~/Library/Application Support/Agent S/agents.json").stringByExpandingTildeInPath;
  const saved = $.NSString.stringWithContentsOfFileEncodingError(file, $.NSUTF8StringEncoding, null);
  const [{ items }] = JSON.parse(saved.js);
  const said = items.findLastIndex(({ kind, text }) => kind.user && text === words.trim());
  return items.slice(said).map((item) => JSON.stringify(item)).join("\n");
}

function run([what]) {
  const words = ObjC.unwrap($.NSProcessInfo.processInfo.environment.objectForKey("TIDE_INSTRUCTION"));
  if (what === "say") return handOver(() => say(words));
  return { ready, end }[what](words);
}
