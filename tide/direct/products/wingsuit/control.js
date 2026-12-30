// control.js ready | task: wait until Wingsuit takes tasks, or give it the task, answer what it asks,
// and wait for its end.
// control.js local | attend, for tide run --speech: see that what it hears stays in the machine, or
// answer what it asks for as long as the machine runs.
//
// Wingsuit is spoken to and has no field to type in. While its debug log is on it also takes a
// sentence as a notification, and does with it what it does with one it has heard (Sources/main.swift);
// its authors made their demos that way. The log says what comes of it. Its MCP server is no way in: it
// tells the model that another program asks, not the user, and leaves out what Wingsuit does by itself.

ObjC.import("AppKit");
ObjC.import("CoreGraphics");

const here = Application.currentApplication();
here.includeStandardAdditions = true;

const LOG = "/logs/agent/wingsuit/Wingsuit.log";
// How the log says that a sentence is done: by the model, or by Wingsuit itself, which passes to the
// model what it did not find.
const END = /^(brain: |result: (?!No Chrome tab|I can't find|Chrome isn't open))/;
// Sentences that begin so only stop what it does; the log has no end for them.
const STOP = /^[\s\p{P}]*(stop|cancel|never ?mind|shut up|quiet)\b/iu;

const read = (file) =>
  $.NSString.stringWithContentsOfFileEncodingError(file, $.NSUTF8StringEncoding, $()).js || "";

// The entries of the log without their times. One can have several lines.
const log = () => read(LOG).split(/^\d{4}-\d\d-\d\dT[\d:]+Z /m).slice(1).map((entry) => entry.trimEnd());

// macOS hands counts to JavaScript as text.
const running = () =>
  Number($.NSRunningApplication.runningApplicationsWithBundleIdentifier("ai.fyltre.wingsuit").count) > 0;

function say(words) {
  $.NSDistributedNotificationCenter.defaultCenter
    .postNotificationNameObjectUserInfoDeliverImmediately("ai.fyltre.wingsuit.say", words, $(), true);
}

// Whoever speaks to Wingsuit presses its key. After three minutes without a key or the mouse it tells
// the model that the user is away and has to be read everything aloud, so this moves the pointer to
// where it is.
function beThere() {
  const place = $.CGEventGetLocation($.CGEventCreate($()));
  $.CGEventPost($.kCGHIDEventTap, $.CGEventCreateMouseEvent($(), $.kCGEventMouseMoved, place, 0));
}

function atWork() {
  const last = log().filter((entry) => END.test(entry) || /^command: (?!(yes|no) →)/.test(entry)).pop();
  return last !== undefined && last.startsWith("command: ");
}

// It takes a yes or a no that is said for the answer to its pop-up.
function answer(question) {
  const quoted = "'" + question.replace(/'/g, "'\\''") + "'";
  say(here.doShellScript(`"$TIDE_USER" asks ${quoted}`));
}

function ready() {
  for (let i = 0; i < 120; i++) {
    const started = log();
    // The last thing it does when it starts.
    if (started.some((entry) => entry.startsWith("hotkey ⌃⌥Space"))) {
      const permissions = started.find((entry) => entry.startsWith("permissions: "));
      if (/(Microphone|Speech Recognition|Accessibility|Screen Recording): NO/.test(permissions)) {
        throw Error("Wingsuit lacks a permission: " + permissions);
      }
      return "ready";
    }
    delay(0.5);
  }
  throw Error("Wingsuit takes no tasks: " + log().join("\n"));
}

function task() {
  const words = $.NSProcessInfo.processInfo.environment.objectForKey("TIDE_INSTRUCTION").js;
  beThere();
  // It refuses a sentence while it works, but its key and a voice both end that work first.
  if (atWork()) say("stop");
  delay(0.2);
  let seen = log().length;
  let taken = false;
  say(words);
  for (;;) {
    delay(0.1);
    if (!running()) throw Error("Wingsuit quit");
    for (const entry of log().slice(seen)) {
      seen += 1;
      if (entry.startsWith("pop-up: ")) answer(entry.slice("pop-up: ".length));
      else if (END.test(entry)) return entry;
      else if (entry === "state: idle") return "It took this as a goodbye.";
      else if (entry.startsWith("command: ") && !taken) {
        taken = true;
        if (STOP.test(words)) return "It took this as an order to stop what it does.";
      } else if (/^command: (?!(yes|no) →)/.test(entry)) return "dropped for a newer sentence";
    }
  }
}

// Wingsuit takes macOS's newer recogniser, which works in the machine alone. Where there is none, as in
// a virtual machine, it takes the older, which sends the sound to Apple when macOS lacks the language
// (install.sh).
function local() {
  if (!log().some((entry) => /^SpeechAnalyzer (unavailable|setup failed)/.test(entry))) return "local";
  ObjC.import("Speech");
  const british = $.NSLocale.alloc.initWithLocaleIdentifier("en-GB");
  if ($.SFSpeechRecognizer.alloc.initWithLocale(british).supportsOnDeviceRecognition) return "local";
  throw Error("macOS has no speech model for British English, so Wingsuit sends what it hears to Apple");
}

function attend() {
  for (let seen = log().length; ; delay(0.1)) {
    for (const entry of log().slice(seen)) {
      seen += 1;
      if (entry.startsWith("pop-up: ")) answer(entry.slice("pop-up: ".length));
    }
  }
}

function run([way]) {
  return { ready, task, local, attend }[way]();
}
