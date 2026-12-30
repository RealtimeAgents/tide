// control.js ready | task: wait until Airglide takes sentences, or give it the sentence, have the user
// confirm what it asks, and wait for its end.
// control.js chinese | listen | watch, for spoken sentences: have it expect Chinese, switch its microphone
// on, or have the user confirm what it asks for as long as it runs.
//
// Airglide has no way in for other programs. So the sentence goes into the text field of its bar, through
// the accessibility interface: no mouse, no key, no clipboard, and the application in front stays there.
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

function get(element, name) {
  const to = Ref();
  return $.AXUIElementCopyAttributeValue(element, $(name), to) ? undefined : to[0];
}
function text(element, name) {
  const value = get(element, name);
  return (value && ObjC.unwrap(value)) || "";
}
const set = (element, name, value) => $.AXUIElementSetAttributeValue(element, $(name), $(value));
const press = ({ element }) => $.AXUIElementPerformAction(element, $("AXPress")) === 0;

function children(element) {
  const list = get(element, "AXChildren");
  return list ? Array.from({ length: list.count }, (_, i) => list.objectAtIndex(i)) : [];
}

// What lies in an element, in the order it is shown.
const parts = (element) =>
  children(element).flatMap((child) => {
    const role = text(child, "AXRole");
    const names = role === "AXStaticText" ? ["AXValue"] : ["AXDescription", "AXTitle"];
    const label = names.map((name) => text(child, name)).find(Boolean) || "";
    return [{ role, label, element: child }, ...parts(child)];
  });

// The parts of each of its windows. The bar has none while Airglide clicks or types: it hides then.
function windows() {
  const running = $.NSRunningApplication.runningApplicationsWithBundleIdentifier("io.github.castor639.airglide");
  if (!Number(running.count)) throw new Error("Airglide has quit");
  const app = $.AXUIElementCreateApplication(running.objectAtIndex(0).processIdentifier);
  return children(app).filter((child) => text(child, "AXRole") !== "AXMenuBar").map(parts);
}
const find = (...labels) => windows().flat().find(({ label }) => labels.includes(label));
const field = () => windows().flat().find(({ role }) => role === "AXTextField");
const said = (shown) => shown.filter(({ role }) => role === "AXStaticText").map(({ label }) => label).join(" · ");

function wait(what, found) {
  for (const end = Date.now() + 30000; Date.now() < end; delay(0.2)) {
    const value = found();
    if (value) return value;
  }
  throw new Error(`Airglide ${what}. It shows: ${said(windows().flat())}`);
}

function ready() {
  wait("shows no bar", () => find("Open Airglide"));
  return "ready";
}

// Have the user confirm what Airglide asks. False when it asks nothing.
function confirmed(shown) {
  const bar = shown.find((window) => window.some(({ label }) => label === "Allow once"));
  if (!bar) return false;
  const question = said(bar.slice(0, bar.findIndex(({ label }) => label === "Allow once")));
  const quoted = "'" + question.replace(/'/g, "'\\''") + "'";
  const answer = here.doShellScript(`"$TIDE_USER" asks ${quoted}`);
  const button = find(answer === "yes" ? "Allow once" : "Stop");
  if (button) press(button);
  wait("still asks", () => !find("Allow once"));
  return true;
}

function openField() {
  const mark = wait("shows no bar", () => find("Open Airglide", "Collapse Airglide"));
  if (mark.label === "Open Airglide") press(mark);
}

function send(words) {
  openField();
  const button = wait("does not take the sentence into its field", () => {
    const { element } = field() || {};
    if (!element) return null;
    const written = text(element, "AXValue");
    if (written === words) return find("Send");
    set(element, "AXFocused", true);
    // After a sentence that failed, that one stands in the field again.
    if (written) set(element, "AXValue", "");
    // Inserted, as typing does it: a new AXValue would be shown and never reach the application.
    set(element, "AXSelectedText", words);
    return null;
  });
  press(button);
  wait("does not send the sentence", () => !field());
}

// What `send` returns. When the sentence does not arrive, this ends with 75, by which tide knows that it says
// nothing of the product; one that has quit failed by itself.
function handOver(send) {
  try { return send(); } catch (error) {
    if (!Number($.NSRunningApplication.runningApplicationsWithBundleIdentifier("io.github.castor639.airglide").count)) throw error;
    console.log(error.message);
    $.exit(75);
  }
}

function task(words) {
  handOver(() => send(words));
  for (;; delay(0.2)) {
    const shown = windows();
    const labels = shown.flat().map(({ label }) => label);
    if (!confirmed(shown) && labels.includes("Open Airglide") && !labels.includes("Stop")) {
      return "Airglide ended: " + said(shown.flat());
    }
  }
}

function watch() {
  for (;; delay(0.2)) confirmed(windows());
}

// Its microphone stays on until it is told to stop or its recogniser fails. macOS lists who uses one.
const hears = () => here.doShellScript("pmset -g assertions | grep audio-in || true") !== "";
function listen() {
  if (hears()) return "it listens";
  openField();
  press(wait("shows no microphone", () => find("Toggle microphone")));
  delay(2); // when it cannot recognise speech, it switches the microphone off again and says why
  wait("does not listen", hears);
  return "it listens now";
}

function run([what]) {
  if (what === "ready") return ready();
  if (what === "chinese") return send("listen in mandarin"); // its own words for this, said or typed
  if (what === "listen") return listen();
  if (what === "watch") return watch();
  const words = ObjC.unwrap($.NSProcessInfo.processInfo.environment.objectForKey("TIDE_INSTRUCTION"));
  return task(words.trim().replace(/\s*\n\s*/g, " ")); // the field holds one line
}
