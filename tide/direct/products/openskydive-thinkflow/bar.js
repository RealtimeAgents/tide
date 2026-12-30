// bar.js say | question | yes | no | tidy | listen | rehearse: what a person does in openSkydive's bar,
// through the accessibility interface, without mouse and keys. The bar and the owl in the corner are web
// pages, each in a window.
//
//   say        sends TIDE_INSTRUCTION from the bar's text field, and prints the name of the button that
//              did: "Run" begins a task, "Change" gives the one that runs new words
//   question   prints what openSkydive asks permission for now, and nothing when it asks nothing
//   yes, no    presses the button that allows it, or "Skip"
//   tidy       closes the setup window, if that opens within three seconds
//   listen     opens the bar, which then listens; while a task runs it does not, so this waits for the end
//   rehearse   lets it listen once and puts the bar away, or tells why it does not listen
//
// It asks macOS directly: through System Events one look at the bar can take longer than the bar stays as
// it is while openSkydive works.
ObjC.import("AppKit");
ObjC.import("ApplicationServices");
ObjC.import("stdlib");
for (const [name, type] of Object.entries({
  AXUIElementCreateApplication: ["id", ["int"]],
  AXUIElementCopyAttributeValue: ["int", ["id", "id", "id *"]],
  AXUIElementSetAttributeValue: ["int", ["id", "id", "id"]],
  AXUIElementPerformAction: ["int", ["id", "id"]],
})) ObjC.bindFunction(name, type);

function get(element, name) {
  const value = Ref();
  return $.AXUIElementCopyAttributeValue(element, $(name), value) === 0 ? value[0] : null;
}
const text = (element, name) => String((get(element, name) && ObjC.unwrap(get(element, name))) || "");
const enabled = (element) => Number(ObjC.unwrap(get(element, "AXEnabled"))) === 1;
const set = (element, name, value) => $.AXUIElementSetAttributeValue(element, $(name), $(value));
const press = (element) => $.AXUIElementPerformAction(element, $("AXPress"));

function list(element, name) {
  const found = get(element, name);
  return found ? Array.from({ length: found.count }, (_, index) => found.objectAtIndex(index)) : [];
}

function windowOf(title) {
  const id = "dev.thinkflowlab.openskydive";
  const running = $.NSRunningApplication.runningApplicationsWithBundleIdentifier(id).firstObject;
  if (running.isNil()) throw new Error("openSkydive has quit");
  const windows = list($.AXUIElementCreateApplication(running.processIdentifier), "AXWindows");
  return windows.find((window) => text(window, "AXTitle") === title);
}

const within = (element) => list(element, "AXChildren").flatMap((child) => [child, ...within(child)]);

// The parts of a window that have this role: none while it is hidden.
function parts(title, role) {
  const window = windowOf(title);
  return window ? within(window).filter((part) => text(part, "AXRole") === role) : [];
}
const buttons = () => parts("openSkydive", "AXButton");
const owl = () => parts("openSkydive mascot", "AXButton")[0];
// A button with words on it has them as its title, one with a picture has a description.
const called = (name) => (button) => [text(button, "AXTitle"), text(button, "AXDescription")].includes(name);

// What `look` finds within `seconds`. It fails while a window is changing.
function wait(seconds, look) {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; delay(0.1)) {
    try {
      const found = look();
      if (found) return found;
    } catch (error) {
      continue;
    }
  }
  return null;
}

function need(what, look) {
  const found = wait(10, look);
  if (!found) throw new Error("openSkydive shows no " + what);
  return found;
}

function say(words) {
  const field = () => parts("openSkydive", "AXTextArea").find(enabled);
  if (!wait(0.1, field)) press(need("owl", owl)); // which opens the bar
  const box = need("text field", field);
  set(box, "AXFocused", true);
  // WebKit inserts a new value as typing does, so the page hears of it. It ignores AXSelectedText.
  set(box, "AXValue", words);
  // While a task runs "Run" can be the button that allows a step.
  let name;
  const button = need("button to send with", () => {
    const shown = buttons().filter(enabled);
    name = ["Change", "Run"].find((one) => shown.some(called(one)));
    return name && shown.find(called(name));
  });
  press(button);
  // A new task puts the bar away and gives the keyboard back. After a change that is left to the person.
  if (name === "Change") press(need("Collapse", () => buttons().find(called("Collapse"))));
  return name;
}

// The button to press for the question: it has the step's name, such as "Delete", and stands before
// "Skip". For a long question "Review" stands there first, which opens it, and then "Show the rest" has
// to be pressed until all of it was in view.
function next() {
  const shown = buttons();
  const rest = shown.find(called("Show the rest"));
  return rest || shown[shown.findIndex(called("Skip")) - 1];
}

function question() {
  if (!wait(3, next)) return "";
  delay(0.3); // the owl hears of it from the bar
  return text(owl(), "AXDescription").replace("openSkydive: ", "");
}

function answer(yes) {
  for (const end = Date.now() + 60000; Date.now() < end; delay(0.3)) {
    const button = wait(1, yes ? next : () => next() && buttons().find(called("Skip")));
    if (!button) return "";
    try {
      if (enabled(button)) press(button);
    } catch (error) {
      continue; // the bar changed meanwhile
    }
  }
  throw new Error("openSkydive's question stays");
}

function tidy() {
  const setup = wait(3, () => windowOf("Welcome to openSkydive"));
  if (setup) press(get(setup, "AXCloseButton"));
}

function listen() {
  for (const end = Date.now() + 12000; buttons().some(called("Stop")); delay(0.2)) {
    if (Date.now() > end) throw new Error("openSkydive does not listen while it works on a task");
  }
  // Its button for the microphone is one that stays pressed: a check box here.
  const microphone = parts("openSkydive", "AXCheckBox").find(called("Microphone"));
  if (!microphone) press(need("owl", owl));
  else if (!Number(text(microphone, "AXValue"))) press(microphone);
}

function rehearse() {
  const here = Application.currentApplication();
  here.includeStandardAdditions = true;
  listen();
  if (!wait(60, () => here.doShellScript("pmset -g assertions | grep -c audio-in || true") !== "0")) {
    throw new Error("It does not listen: " + parts("openSkydive", "AXStaticText").map((part) => text(part, "AXValue")).join(" | "));
  }
  press(need("Collapse", () => buttons().find(called("Collapse"))));
}

function run([what]) {
  if (what === "tidy") return tidy();
  if (what === "question") return question();
  if (what === "yes" || what === "no") return answer(what === "yes");
  if (what === "listen") return listen();
  if (what === "rehearse") return rehearse();
  try {
    return say(ObjC.unwrap($.NSProcessInfo.processInfo.environment.objectForKey("TIDE_INSTRUCTION")));
  } catch (error) {
    windowOf("openSkydive"); // which fails once it has quit
    console.log(error.message);
    $.exit(75); // by which tide knows that the sentence did not arrive, and nothing is said of the product
  }
}
