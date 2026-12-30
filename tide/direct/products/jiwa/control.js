// control.js ready | task: wait until Jiwa takes tasks, or give it the task, have the user confirm what
// it asks, and wait for its end.
//
// Jiwa has no way in for other programs. Its windows are web pages, though, so this calls, through
// Chromium's debugging port, what its bar's own text field and settings call (app/bar.js).

const { execFile } = require("node:child_process");
const { setTimeout: sleep } = require("node:timers/promises");

const BAR = "/app/bar.html";
const DASHBOARD = "/app/jiwa.html";
const QUESTION = "/app/controls/review.html";

// Whether the user says yes to it.
const confirmed = (question) =>
  new Promise((resolve, reject) =>
    execFile(process.env.TIDE_USER, ["asks", question], (error, answer) =>
      error ? reject(error) : resolve(answer.trim() === "yes"),
    ),
  );

// A line to one of its windows: `send` a command, `run` code there and return its value. What the page
// logs as ("tide", JSON) goes to `hear`.
async function connect(file, hear) {
  const pages = await (await fetch("http://127.0.0.1:9222/json/list")).json();
  const page = pages.find((page) => page.url.endsWith(file));
  if (!page) throw Error("Jiwa has no window " + file);
  const socket = new WebSocket(page.webSocketDebuggerUrl);
  const waiting = [];
  const closed = new Promise((_, reject) => {
    socket.onclose = () => reject(Error("Jiwa closed its window " + file));
  });
  closed.catch(() => {}); // it may close while nobody waits for an answer
  await Promise.race([new Promise((resolve) => (socket.onopen = resolve)), closed]);
  socket.onmessage = ({ data }) => {
    const { id, method, params, result } = JSON.parse(data);
    if (method === "Runtime.consoleAPICalled" && params.args[0]?.value === "tide")
      hear(...JSON.parse(params.args[1].value));
    waiting[id]?.(result);
  };
  const send = (method, params) =>
    Promise.race([
      new Promise((resolve) => {
        socket.send(JSON.stringify({ id: waiting.push(resolve) - 1, method, params }));
      }),
      closed,
    ]);
  const run = async (code) => {
    const given = { expression: code, awaitPromise: true, returnByValue: true };
    const { result, exceptionDetails } = await send("Runtime.evaluate", given);
    if (exceptionDetails) throw Error(result.description);
    return result.value;
  };
  return { send, run, closed, close: () => socket.close() };
}

async function ready() {
  const model = process.env.TIDE_MODEL;
  let missing;
  for (const end = Date.now() + 120_000; Date.now() < end; await sleep(1000)) {
    try {
      (await connect(DASHBOARD)).close();
      const { run, close } = await connect(BAR);
      const { input } = await run(`sky.invoke("permissions")`);
      const models = await run(`sky.invoke("models")`); // with a ChatGPT plan, none without a sign-in
      // Its own check takes a test picture. After that it may miss Whisper, which it comes without.
      const picture = await run(`sky.invoke("testAccess").then(() => "", (e) => e.message)`);
      // It connects to ChatGPT ahead when it is opened or somebody begins to type, but not at login.
      await run(`sky.send("warm")`);
      close();
      missing = [
        ...(input === "ready" ? [] : ["it may not use the mouse and the keyboard"]),
        ...(models.some(({ id }) => id === model) ? [] : [`the account has no model ${model}`]),
        ...(!picture || picture.includes("Whisper") ? [] : [picture]),
      ];
      if (!missing.length) return console.log("ready");
    } catch (error) {
      missing = [error.message];
    }
  }
  console.log("Jiwa takes no tasks:", missing.join("; "));
  process.exitCode = 1;
}

const print = (...words) => console.log(new Date().toISOString(), ...words);

// It asks in a window of its own, for 24 seconds. The button there takes no click that a script in the
// page makes, but one that the port sends it.
async function confirm() {
  const { send, run } = await connect(QUESTION);
  const { question, yes, no } = await run(`(() => {
    const details = document.getElementById("details");
    details.scrollTop = details.scrollHeight; // it wants a long text read to its end
    const middle = (id) => {
      const { x, y, width, height } = document.getElementById(id).getBoundingClientRect();
      return { x: x + width / 2, y: y + height / 2 };
    };
    const question = document.getElementById("title").textContent + " " + details.textContent;
    return { question, yes: middle("allow"), no: middle("cancel") };
  })()`);
  const middle = (await confirmed(question)) ? yes : no;
  // The button does nothing in the window's first moments, so this clicks until the window closes,
  // which is an error here.
  for (;;) {
    const click = { ...middle, button: "left", clickCount: 1 };
    await send("Input.dispatchMouseEvent", { type: "mousePressed", ...click });
    await send("Input.dispatchMouseEvent", { type: "mouseReleased", ...click });
    await sleep(100);
  }
}

async function task() {
  let newer = false; // the user has said something else since
  let saying = ""; // a reply grows word by word; it is printed once something else follows
  let done, ending;

  function end(how) {
    console.log("Jiwa ended:", JSON.stringify(how));
    process.exit();
  }
  // It does "open Notes and write a list" as two tasks. The second begins within two seconds of the
  // first one's end, and only after a "done".
  function endUnlessMore(how) {
    clearTimeout(ending);
    done = how;
    ending = setTimeout(end, 3000, how);
  }

  const heard = {
    sentence: (id) => (newer = id !== process.pid),
    cancel: () => newer && end(done ?? "a newer sentence came"),
    busy(busy) {
      if (!busy) return;
      clearTimeout(ending);
      done = undefined;
    },
    status(text) {
      if (saying) print(saying);
      saying = "";
      print(text);
    },
    answering: (text) => (saying = text),
    review: (asks) => asks && !newer && confirm().catch(() => {}), // answered, or taken back by Jiwa
    reset: () => endUnlessMore("stopped"), // mostly the reason follows at once, as its end
    end: (how) => (how.kind === "done" ? endUnlessMore(how) : end(how)),
  };
  const bar = await connect(BAR, (name, data) => heard[name]?.(data));

  // It opens YouTube, Google and searches there by itself, and tells only its dashboard. That also
  // hears what each step aims at.
  const dashboard = await connect(DASHBOARD, (kind, text) => {
    if (kind === "step") print(text);
    if (kind === "error" && !newer) end(text);
    if (kind === "done" && text.startsWith("Opened ")) endUnlessMore(text);
  });

  // Each page passes on what it is told, once however many sentences there are.
  for (const [page, listen] of [
    [bar, `sky.on("ui", (name, data) => tell(name, data))`],
    [dashboard, `pilot.watch(({ kind, text }) => tell(kind, text))`],
  ]) {
    await page.send("Runtime.discardConsoleEntries"); // an earlier task's
    await page.send("Runtime.enable");
    await page.run(`if (!window.tell) {
      window.tell = (...words) => console.log("tide", JSON.stringify(words));
      ${listen};
    }`);
  }
  const sentence = JSON.stringify(process.env.TIDE_INSTRUCTION);
  await bar.run(`tell("sentence", ${process.pid}); sky.send("command", ${sentence});`);
  await Promise.race([bar.closed, dashboard.closed]);
}

({ ready, task })[process.argv[2]]();
