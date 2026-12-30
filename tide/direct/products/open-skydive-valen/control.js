// control.js ready | task: wait until Open Skydive takes tasks, or give it the task and wait for its end.
//
// Its own server, for MCP, carries out single steps and takes no task. Its window is a web page,
// though, so this sends, through Chromium's debugging port, what the window's own field and buttons
// send (ui/app.mjs, ui/launch.mjs).

const { execFile } = require("node:child_process");
const { setTimeout: sleep } = require("node:timers/promises");

// Whether the user says yes to it. Through sh, as Windows starts no shell script by itself.
const confirmed = (question) =>
  new Promise((resolve, reject) =>
    execFile("sh", [process.env.TIDE_USER, "asks", question], (error, answer) =>
      error ? reject(error) : resolve(answer.trim() === "yes"),
    ),
  );

// Run `work` in the window with `given` and return its value. What it logs is printed as it comes; what
// it logs as ("asks", question) the user confirms, and the window gets the answer.
async function inWindow(work, given) {
  const pages = await (await fetch("http://127.0.0.1:9222/json/list")).json();
  const page = pages.find((page) => page.url.endsWith("/ui/index.html"));
  if (!page) throw Error("Open Skydive shows no window");
  const socket = new WebSocket(page.webSocketDebuggerUrl);
  const { result, exceptionDetails } = await new Promise((resolve, reject) => {
    const send = (id, method, params) => socket.send(JSON.stringify({ id, method, params }));
    const tell = (yes) => send(4, "Runtime.evaluate", { expression: `window.request.answer(${yes})` });
    socket.onopen = () => {
      send(1, "Runtime.discardConsoleEntries"); // an earlier task's
      send(2, "Runtime.enable");
      const expression = `(${work})(${JSON.stringify(given)})`;
      send(3, "Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    };
    socket.onmessage = ({ data }) => {
      const { id, method, params, result } = JSON.parse(data);
      if (method === "Runtime.consoleAPICalled") {
        const [text, question] = params.args.map((arg) => arg.value);
        console.log(text, question ?? "");
        if (text === "asks") confirmed(question).then(tell, reject);
      }
      if (id === 3) resolve(result);
    };
    socket.onclose = () => reject(Error("Open Skydive quit"));
  });
  socket.close();
  if (exceptionDetails) throw Error(result.description);
  return result.value;
}

// In the window: start desktop control, or say what is missing for it.
async function start(model) {
  const call = async (name, value) => {
    const reply = await sky.call(name, value);
    if (reply?.error) throw Error(reply.error);
    return reply;
  };
  const first = navigator.platform.startsWith("Mac") ? "macIntro" : "launch";
  if (document.getElementById(first).hidden) return ["its first window"];
  // Windows has no such permissions; what it says there is whether it can work on the desktop at all.
  const { display, accessibility = display, screen = display } = await call("permissions");
  const codex = await call("codexStatus");
  const missing = [
    ...(accessibility ? [] : ["the permission Accessibility"]),
    ...(screen ? [] : ["the permission Screen Recording"]),
    ...(codex.ok ? [] : [`Codex (${codex.code})`]),
    ...(!codex.ok || codex.models.some(({ id }) => id === model) ? [] : [`the model ${model}`]),
  ];
  // What its button for this sends when nothing in the form was changed but the approvals.
  if (!missing.length)
    await call("configure", {
      desktop: true,
      mode: "vision",
      modelSlot: "codex",
      brain: "single",
      speed: "fast",
      incremental: true,
      continuous: true,
      quick: true,
      countdown: false,
      askPolicy: "turbo",
    });
  return missing;
}

// In the window: give it the sentence, pass on what it asks, and return how it ended.
async function work(sentence) {
  const shown = (id) => document.getElementById(id).textContent.trim();
  const mine = (window.request = {});
  let state = {};
  let answered = false;
  mine.answer = (yes) => state.phase === "review" && document.getElementById(yes ? "allow" : "deny").click();
  const forget = sky.listen((name, data) => {
    if (name !== "state" || window.request !== mine) return;
    state = data;
    console.log(`${new Date().toISOString()} ${data.phase}: ${shown("status")}`);
    if (data.phase !== "review") return;
    const question = ["status", "messageRecipient", "why"].map(shown).filter(Boolean);
    console.log("asks", question.join(" · "));
  });
  const reply = sky.call("submit", sentence).finally(() => (answered = true));
  const working = () => !answered || ["thinking", "running", "review"].includes(state.phase);
  // It answers when the task is over; its last states may come after the answer.
  do await new Promise((resolve) => setTimeout(resolve, 250));
  while (window.request === mine && working());
  forget();
  if (window.request !== mine) return { end: "a newer sentence came" };
  const { error } = (await reply) ?? {};
  if (error) throw Error(error);
  return { end: state.phase, text: state.text, report: state.report };
}

async function ready() {
  let missing;
  for (let i = 0; i < 60; i++) {
    try {
      missing = await inWindow(start, process.env.TIDE_MODEL);
      if (!missing.length) return console.log("ready");
    } catch (error) {
      missing = [error.message];
    }
    await sleep(1000);
  }
  console.log("Open Skydive takes no tasks. Missing:", missing.join("; "));
  process.exitCode = 1;
}

async function task() {
  console.log(JSON.stringify(await inWindow(work, process.env.TIDE_INSTRUCTION)));
}

({ ready, task })[process.argv[2]]();
