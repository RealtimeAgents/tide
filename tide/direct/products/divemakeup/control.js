// control.js ready | task: wait until Dive Makeup takes tasks, or give it the task and wait for its end.
//
// Its MCP server offers single actions and only stores a task that is created there. So the sentence
// goes into the text field of its floating bar, through the accessibility interface: no mouse, no
// keyboard, no clipboard. The field opens with the quick settings, since the bar's own prompt would
// start to listen as well. What became of a task stands in its database.
ObjC.import("Foundation");
ObjC.import("stdlib");
const here = Application.currentApplication();
here.includeStandardAdditions = true;
const shell = (command) => here.doShellScript(command, { alteringLineEndings: false }).trim();
const sql = (query) =>
  shell(`sqlite3 -readonly "$HOME/Library/Application Support/DiveMakeup/state/divemakeup.db" "${query}"`);
const newest = () => sql("SELECT id FROM tasks ORDER BY created_at_unix_ms DESC LIMIT 1");

// It watches the mouse and keyboard to make way for the user. When the machine stands still for 1.5 s,
// as one that has just started may, the watch ends for good: it stops each task at once from then on,
// though the bar still says Full Auto. Only a new start helps.
const stalled = () => shell("grep -c 'takeover monitor degraded' /logs/agent/divemakeup/app.log || true") !== "0";
const STALLED = "This machine stood still, and Dive Makeup acts no more until it is started again";

// The bar is one window; with its field open, another takes its place.
const bar = Application("System Events").processes.byName("dive").windows[0];
const field = bar.textFields[0];
const button = (label) => bar.groups.whose({ description: label })[0];
const texts = () => bar.staticTexts.value().join(" | ");

// Whether `done` comes true within `seconds`. It fails while a window is changing.
function wait(seconds, done) {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; delay(0.1)) {
    try { if (done()) return true; } catch (error) { continue; }
  }
  return false;
}

function press(label) {
  if (!wait(30, () => button(label).exists())) throw new Error("Dive Makeup shows no button " + label);
  button(label).actions.byName("AXPress").perform();
}

function ready() {
  // The bar names its mode, which is Read-Only until it may act.
  if (!wait(30, () => button("Full Auto").exists())) throw new Error("Dive Makeup is not in Full Auto");
  if (wait(5, stalled)) throw new Error(STALLED);
  return "ready";
}

// Ends with 75, by which tide knows that this says nothing of the product: the sentence did not arrive, or the
// machine stood still. One that has quit failed by itself.
function nothingSaid(error) {
  if (!Application("System Events").processes.byName("dive").exists()) throw error;
  console.log(error.message);
  $.exit(75);
}

// Gives it the sentence; what it said when it made no task of it.
function send(words, before) {
  // The field is open already when the last task ended with a question.
  if (!field.exists()) {
    // On a slow machine its parts can lose each other, and it goes back to Read-Only by itself.
    if (!wait(10, () => button("Full Auto").exists())) throw new Error("Dive Makeup left Full Auto: " + texts());
    press("Quick Settings");
  }
  if (!wait(10, () => { field.value = words; return field.value() === words; })) throw new Error("It shows no text field");
  press("Send");
  if (!wait(2, () => !field.exists())) {
    // It obeys some words by itself, such as "pause" and "undo", and stays open to say so.
    const said = texts();
    press("Close");
    return said;
  }
  if (!wait(30, () => newest() !== before)) throw new Error("Dive Makeup started no task: " + texts());
  return null;
}

function task(words) {
  const before = newest();
  let said;
  try { said = send(words, before); } catch (error) { nothingSaid(error); }
  if (said !== null) return "no task: " + said;
  const id = newest();
  while (shell(`pgrep -f 'dive-runtime .*${id}' || true`)) delay(0.25);
  const end = sql(`SELECT 'step ' || seq, action_kind, summary, 'outcome ' || outcome FROM task_steps WHERE task_id = '${id}' ORDER BY seq;
    SELECT status, spoken_summary, resume_note FROM tasks WHERE id = '${id}'`);
  if (end.includes("epoch revoked") && stalled()) nothingSaid(new Error(STALLED));
  return end;
}

function run([what]) {
  if (what === "ready") return ready();
  return task(ObjC.unwrap($.NSProcessInfo.processInfo.environment.objectForKey("TIDE_INSTRUCTION")));
}
