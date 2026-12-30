// control.js ready | task: wait until AnyDive takes tasks, or give it the task, have the user confirm
// what it asks, and wait for its end.
//
// AnyDive has no way in for other programs. Its windows are web pages, though, so this calls, through
// Chromium's debugging port, what its bar's own text field and settings call (app/bar.js).

const { execFile, spawn } = require("node:child_process");
const { setTimeout: sleep } = require("node:timers/promises");

async function page(file) {
  const pages = await (await fetch("http://127.0.0.1:9222/json/list")).json();
  return pages.find((page) => page.url.endsWith(file));
}

// A line to one of its windows: `send` a command, `run` code there and return its value.
async function connect(page) {
  const socket = new WebSocket(page.webSocketDebuggerUrl);
  const waiting = [];
  const closed = new Promise((_, reject) => {
    socket.onclose = () => reject(Error("AnyDive closed its window"));
  });
  closed.catch(() => {}); // it may close while nobody waits for an answer
  await Promise.race([new Promise((resolve) => (socket.onopen = resolve)), closed]);
  socket.onmessage = ({ data }) => {
    const { id, method, params, result } = JSON.parse(data);
    if (method === "Runtime.consoleAPICalled") console.log(params.args[0].value);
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
  return { send, run, close: () => socket.close() };
}

async function bar() {
  const found = await page("/app/bar.html");
  if (!found) throw Error("AnyDive shows no bar");
  return connect(found);
}

async function ready() {
  const model = process.env.TIDE_MODEL;
  let missing;
  for (let i = 0; i < 60; i++) {
    try {
      const { run, close } = await bar();
      const { input, screen } = await run(`anydive.invoke("permissions")`);
      const models = await run(`anydive.invoke("account")`); // none without a sign-in
      close();
      missing = [
        ...(input === "ready" ? [] : ["it may not use the mouse and the keyboard"]),
        ...(screen === "ready" ? [] : ["it may not see the screen"]),
        ...(models.some(({ id }) => id === model) ? [] : [`the account has no model ${model}`]),
      ];
      if (!missing.length) return console.log("ready");
    } catch (error) {
      missing = [error.message];
    }
    await sleep(1000);
  }
  console.log("AnyDive takes no tasks:", missing.join("; "));
  process.exitCode = 1;
}

// Whether the user says yes to it.
const confirmed = (question) =>
  new Promise((resolve, reject) =>
    execFile(process.env.TIDE_USER, ["asks", question], (error, answer) =>
      error ? reject(error) : resolve(answer.trim() === "yes"),
    ),
  );

// Before a click, a key or typing it asks in a window of its own (app/controls/review.html). The
// button there takes no click that a script in the page makes, but one that the port sends it.
async function confirmInput() {
  for (;;) {
    await sleep(100);
    const found = await page("/app/controls/review.html").catch(() => null);
    if (!found) continue;
    try {
      const { send, run } = await connect(found);
      const look = `(() => {
        const text = (id) => document.getElementById(id).textContent;
        const middle = (id) => {
          const { x, y, width, height } = document.getElementById(id).getBoundingClientRect();
          return { x: x + width / 2, y: y + height / 2 };
        };
        const [yes, no] = [middle("allow"), middle("cancel")];
        return { action: text("action"), details: text("details"), yes, no };
      })()`;
      let asked;
      while (!(asked = await run(look)).action) await sleep(50);
      const yes = await confirmed(asked.action + " · " + asked.details);
      const click = { ...(yes ? asked.yes : asked.no), button: "left", clickCount: 1 };
      // The button does nothing until the window's picture is drawn, so this clicks until the
      // window closes, which is an error here.
      for (;;) {
        await send("Input.dispatchMouseEvent", { type: "mousePressed", ...click });
        await send("Input.dispatchMouseEvent", { type: "mouseReleased", ...click });
        await sleep(50);
      }
    } catch {
      // answered, or taken back by AnyDive
    }
  }
}

// Before it writes a text file it asks in a dialog of macOS.
function confirmFiles() {
  const dialogs = spawn("osascript", ["-l", "JavaScript", "confirm.js"], { stdio: "inherit" });
  process.on("exit", () => dialogs.kill());
}

async function task() {
  confirmInput();
  confirmFiles();
  const { send, run } = await bar();
  await send("Runtime.discardConsoleEntries"); // an earlier task's
  await send("Runtime.enable");
  const end = await run(`new Promise((resolve) => {
    const mine = (window.request = {});
    let text = "", at, stopped = false;
    anydive.on("ui", (name, data) => {
      // AnyDive drops what it works on for a newer request.
      if (window.request !== mine) resolve("dropped for a newer request");
      else if (name === "status") {
        // A reply grows word by word; it is printed once something else follows.
        const grows = text && data.startsWith(text);
        if (text && !grows) console.log(at + " " + text);
        if (!grows) at = new Date().toISOString();
        text = data;
        if (stopped) resolve(text);
      } else if (name === "busy" && !data) resolve(text);
      else if (name === "reset") stopped = true; // it gave up; the reason follows
    });
    anydive.send("command", ${JSON.stringify(process.env.TIDE_INSTRUCTION)});
  })`);
  console.log("AnyDive ended:", end);
  process.exit();
}

({ ready, task })[process.argv[2]]();
