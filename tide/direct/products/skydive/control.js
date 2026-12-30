// control.js ready | listen | confirm | task: wait until ChatGPT has opened Skydive; switch its microphone on; have the
// user confirm what it asks, without end; or give it the task and wait for its end.
//
// The sentence goes into the field of its window, as when a person types it there, and the application in front stays
// there.
ObjC.import("AppKit");
ObjC.import("ApplicationServices");
ObjC.import("CoreGraphics");
ObjC.import("Vision");
ObjC.import("stdlib");
for (const [name, type] of Object.entries({
  AXUIElementCreateApplication: ["id", ["int"]],
  AXUIElementCopyAttributeValue: ["int", ["id", "id", "id *"]],
  AXUIElementCopyElementAtPosition: ["int", ["id", "float", "float", "id *"]],
  AXUIElementSetAttributeValue: ["int", ["id", "id", "id"]],
  AXUIElementPerformAction: ["int", ["id", "id"]],
})) ObjC.bindFunction(name, type);
const here = Application.currentApplication();
here.includeStandardAdditions = true;
const shell = (command) => here.doShellScript(command, { alteringLineEndings: false }).trim();

const variable = (name) => ObjC.unwrap($.NSProcessInfo.processInfo.environment.objectForKey(name));

// What `found` gives, once it gives something within `seconds`.
function wait(seconds, found) {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; delay(0.1)) {
    const value = found();
    if (value) return value;
  }
  return null;
}

function processId(bundle) {
  const running = $.NSRunningApplication.runningApplicationsWithBundleIdentifier(bundle);
  return Number(running.count) ? running.objectAtIndex(0).processIdentifier : null;
}

function application(bundle) {
  const id = processId(bundle);
  return id && $.AXUIElementCreateApplication(id);
}

const skydive = () => application("com.openai.sky.dive");

function get(element, name) {
  const to = Ref();
  return element && $.AXUIElementCopyAttributeValue(element, $(name), to) === 0 ? to[0] : null;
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
const set = (element, name, value) => $.AXUIElementSetAttributeValue(element, $(name), $(value));
const press = (element) => !!element && $.AXUIElementPerformAction(element, $("AXPress")) === 0;
const isOn = (element, name) => Number(text(element, name)) === 1 || text(element, name) === "true";

// An item of its menu "Session": Start Voice, Stop Skydive, Show Composer.
const item = (title) =>
  list(get(skydive(), "AXMenuBar"), "AXChildren")
    .filter((menu) => text(menu, "AXTitle") === "Session")
    .flatMap(within)
    .find((element) => text(element, "AXTitle") === title);
const busy = () => isOn(item("Stop Skydive"), "AXEnabled");

// Two numbers, out of "<AXValue 0x6000021b4c60> {value = x:840.000000 y:41.000000 type = kAXValueCGPointType}".
const pair = (value) => ObjC.unwrap(value.description).match(/:-?[\d.]+/g).map((number) => Number(number.slice(1)));

function inTheMiddle(window) {
  const [place, size] = [get(window, "AXPosition"), get(window, "AXSize")];
  if (!place || !size) return []; // it has just closed
  const [[x, y], [width, height]] = [pair(place), pair(size)];
  const found = Ref();
  const failed = $.AXUIElementCopyElementAtPosition(skydive(), x + width / 2, y + height / 2, found);
  return failed ? [] : within(found[0]);
}

// The field it is typed to. At times its window is there and does not tell what it holds; then what lies in
// the window's middle is asked for.
function field() {
  const window = list(skydive(), "AXWindows").find((one) => text(one, "AXTitle") === "Skydive Launcher");
  const isField = (element) => text(element, "AXRole") === "AXTextArea";
  return window ? within(window).find(isField) || inTheMiddle(window).find(isField) : null;
}

function fail(what) {
  const labels = ["AXTitle", "AXDescription", "AXValue"];
  const label = (element) => labels.map((name) => text(element, name)).find(Boolean);
  const shown = list(skydive(), "AXWindows").flatMap(within).map(label);
  throw new Error(`Skydive ${what}. It shows: ${shown.filter(Boolean).join(" · ")}`);
}

const refuse = (element) => /^Don.t Allow$/.test(text(element, "AXTitle")) && press(element);

function ready() {
  // Some seconds after the start macOS asks whether ChatGPT may look for devices on the local network.
  if (!wait(60, () => within(application("com.apple.UserNotificationCenter")).some(refuse))) {
    console.log("macOS did not ask about the local network");
  }
  // ChatGPT gives Skydive up when that does not answer within five seconds, which takes longer the first time
  // in a machine. Its own address for Skydive does what a click on its button does: it tries once more.
  for (let i = 0; i < 9 && !wait(20, field); i++) {
    if (!press(item("Show Composer"))) shell("open -g codex://skydive");
  }
  if (!field()) fail("does not open");
  // The window of ChatGPT shows the conversations of the account.
  Application("System Events").processes.byName("ChatGPT").visible = false;
  return "ready";
}

// Its microphone stays on from then on. macOS lists who uses one.
const listens = () => shell("pmset -g assertions | grep audio-in || true") !== "";
function listen() {
  if (!listens()) press(item("Start Voice"));
  if (!wait(30, listens)) fail("does not listen");
  return "listens";
}

// The sentence goes into the field through the accessibility interface, as typing puts it there: a new AXValue may be
// shown and never reach the application. A click and the Return key send it, both of the machine's own mouse and
// keyboard (TIDE_HAND).
function send(words) {
  const box = wait(1, field) || (press(item("Show Composer")) && wait(5, field));
  if (!box) fail("shows no field");
  if (text(box, "AXValue")) set(box, "AXValue", ""); // an earlier sentence that it did not take
  set(box, "AXSelectedText", words);
  if (!wait(5, () => text(field(), "AXValue") === words)) fail("does not take the sentence");
  // Of a long sentence the field shows the end alone: what is around it says where that is on the screen.
  const shown = get(field(), "AXParent");
  const [[x, y], [width, height]] = [pair(get(shown, "AXPosition")), pair(get(shown, "AXSize"))];
  shell(`'${variable("TIDE_HAND")}' click ${x + width / 2} ${y + height / 2} press enter`);
  if (!wait(5, () => text(field(), "AXValue") !== words)) fail("does not send the sentence");
}

// What it writes down of each task: a number, the request, the state and a title, which can be an answer.
function tasks() {
  const folder = "$HOME/Library/Application Support/com.openai.sky.dive/Tasks";
  const query = "SELECT CAST(record AS TEXT) FROM tasks ORDER BY id";
  const lines = shell(`sqlite3 -readonly "${folder}"/*/primary.sqlite3 '${query}'`).split("\n");
  return lines.filter(Boolean).map((line) => JSON.parse(line));
}

// What `send` returns. When the sentence does not arrive, this ends with 75, by which tide knows that it says
// nothing of the product; one that has quit failed by itself.
function handOver(words) {
  try {
    return send(words);
  } catch (error) {
    if (!skydive()) throw error; // it has quit by itself
    console.log(error.message);
    $.exit(75);
  }
}

function task(words) {
  const before = tasks();
  const atWork = before.some(({ state }) => state === "active");
  handOver(words);
  const mine = () => tasks().slice(before.length); // none for a correction of what it is doing
  if (!atWork && !wait(20, () => mine().length)) fail("does not start");
  const ended = ({ state }) => /^(done|failed|error|stopped|interrupted|cancell?ed)$/.test(state);
  const over = () => !busy() || (mine().length > 0 && mine().every(ended));
  // It may be idle for a moment before it goes on.
  for (let since = Date.now(); Date.now() - since < 2000; delay(0.2)) if (!over()) since = Date.now();
  if (!skydive()) throw new Error("Skydive has quit");
  return mine().map(({ id, state, title, reason }) => JSON.stringify({ id, state, title, reason })).join("\n");
}

// ---- what it asks ---------------------------------------------------------------------------------------------
// Before some things, such as a payment or a security setting, it asks its user, with a question over the screen. That
// stands in windows of its own without a name, whose picture has the writing alone; macOS reads it.
const seen = {}; // of each window the last picture, and what it says
function written() {
  const id = processId("com.openai.sky.dive");
  const all = ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(1, 0))); // those on the screen
  const own = all.filter((one) => one.kCGWindowOwnerPID === id && !one.kCGWindowName);
  return own.map(({ kCGWindowNumber: number }) => said(number)).filter(Boolean).join(" ");
}

function said(number) {
  const file = `/tmp/written-${number}.png`;
  const picture = shell(`screencapture -x -o -l${number} ${file} 2>/dev/null && shasum ${file} || true`);
  if (!picture) return "";
  if (seen[number] && seen[number].picture === picture) return seen[number].text;
  const request = $.VNRecognizeTextRequest.alloc.init;
  // The quick way, a tenth of a second, knows no Chinese.
  if (/^zh/.test(variable("TIDE_LANGUAGE") || "")) request.recognitionLanguages = $(["zh-Hans", "en-US"]);
  else request.recognitionLevel = 1;
  $.VNImageRequestHandler.alloc
    .initWithURLOptions($.NSURL.fileURLWithPath(file), $.NSDictionary.dictionary)
    .performRequestsError($.NSArray.arrayWithObject(request), null);
  const line = (i) => ObjC.unwrap(request.results.objectAtIndex(i).topCandidates(1).objectAtIndex(0).string);
  const text = Array.from({ length: Number(request.results.count) }, (_, i) => line(i)).join(" ");
  seen[number] = { picture, text };
  return text;
}

// Beside the tasks, for as long as the machine lives: has the user confirm what it asks, and tells it what they said.
function confirm() {
  let before = "", answered = "";
  for (;; delay(0.4)) {
    // It writes letter by letter, with a dot at the end: the question is whole when it stays the same.
    const now = busy() ? written().replace(/[\s\u2022\u25cf.]+$/, "") : "";
    const whole = now === before;
    before = now;
    if (now !== answered) answered = "";
    if (!whole || answered || !/[?\uff1f]/.test(now)) continue;
    const answer = shell(`'${variable("TIDE_USER")}' asks '${now.replace(/'/g, "'\\''")}'`);
    console.log(`${now}: ${answer}`);
    try {
      send(answer === "yes" ? "Yes." : "No.");
      answered = now;
    } catch (error) {
      console.log(error.message);
    }
  }
}

function run([what]) {
  if (what === "ready") return ready();
  if (what === "listen") return listen();
  if (what === "confirm") return confirm();
  return task(variable("TIDE_INSTRUCTION").trim().split(/\s*\n\s*/).join(" "));
}
