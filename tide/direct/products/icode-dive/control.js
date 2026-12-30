// control.js ready | task: wait until iCode Dive takes tasks, or give it the task, have the user
// confirm what it asks, and wait for its end.
//
// Its windows take speech alone. They are web pages, though, so this calls, through Chromium's debugging
// port, what its orb calls to begin a session, and presses the button with which it asks. The sentence
// goes to its sidecar (sidecar.sh), and what comes of it stands in the session's journal.

const { execFile } = require("node:child_process");
const { appendFileSync, readFileSync, statSync, writeFileSync } = require("node:fs");
const { setTimeout: sleep } = require("node:timers/promises");

const LOGS = "/logs/agent/icode-dive";

// Run `code` in one of its windows and return its value.
async function inWindow(file, code) {
  const pages = await (await fetch("http://127.0.0.1:9222/json/list")).json();
  const page = pages.find((page) => page.url.endsWith(file));
  if (!page) throw Error("iCode Dive has no window " + file);
  const socket = new WebSocket(page.webSocketDebuggerUrl);
  const { result, exceptionDetails } = await new Promise((resolve, reject) => {
    const params = { expression: code, awaitPromise: true, returnByValue: true };
    socket.onopen = () => socket.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params }));
    socket.onmessage = ({ data }) => resolve(JSON.parse(data).result);
    socket.onclose = () => reject(Error("iCode Dive quit"));
  });
  socket.close();
  if (exceptionDetails) throw Error(result.description);
  return result.value;
}

// A session holds the conversation, for all sentences that follow.
async function begin() {
  const model = JSON.stringify(process.env.TIDE_MODEL);
  const start = `dive.agentStart({ planner: "deepseek", model: ${model} })`;
  const { sessionId } = await inWindow("/bar.html", start);
  writeFileSync(`${LOGS}/session`, sessionId);
}

async function ready() {
  let missing;
  for (let i = 0; i < 60; i++) {
    try {
      await begin();
      return console.log("ready");
    } catch (error) {
      missing = error.message;
    }
    await sleep(1000);
  }
  console.log("iCode Dive takes no tasks:", missing);
  process.exitCode = 1;
}

// Whether the user says yes to it.
const confirmed = (question) =>
  new Promise((resolve, reject) =>
    execFile(process.env.TIDE_USER, ["asks", question], (error, answer) =>
      error ? reject(error) : resolve(answer.trim() === "yes"),
    ),
  );

async function confirm({ requestId }) {
  const pill = `document.querySelector('[data-pill-request="${requestId}"]')`;
  const look = `[...(${pill}?.querySelectorAll(".pill-title, .pill-reason") ?? [])].map((part) => part.textContent).join(" · ")`;
  let question;
  while (!(question = await inWindow("/pill.html", look))) await sleep(50);
  const button = (await confirmed(question)) ? ".pill-allow" : ".pill-deny";
  // It takes a no after 30 seconds, and the pill goes.
  await inWindow("/pill.html", `${pill}?.querySelector("${button}").click()`);
}

async function task() {
  const sessionId = readFileSync(`${LOGS}/session`, "utf8");
  const journal = `${LOGS}/runs/${sessionId}/journal.jsonl`;
  let read = statSync(journal).size;
  const params = { sessionId, text: process.env.TIDE_INSTRUCTION };
  const request = JSON.stringify({ jsonrpc: "2.0", method: "agent.text", params });
  appendFileSync("/tmp/icode-dive.pipe", request + "\n");
  let working = true;
  let full = false;
  while (working) {
    await sleep(100);
    const news = readFileSync(journal).subarray(read);
    const whole = news.subarray(0, news.lastIndexOf("\n") + 1);
    read += whole.length;
    for (const line of whole.toString().split("\n").filter(Boolean)) {
      const event = JSON.parse(line);
      const { timestamp, type, name = "", text, message, error } = event;
      const said = text ?? message ?? error ?? event.reason ?? JSON.stringify(event.arguments);
      if (said) console.log(timestamp, type, name, said);
      if (type === "approval_request") await confirm(event);
      if (error?.includes("action limit reached")) full = true;
      if (type === "state" && event.state === "ready") working = false;
    }
  }
  // After 50 actions a session refuses every further one. A person ends it then and begins another.
  if (full) {
    await inWindow("/bar.html", `dive.agentStop(${JSON.stringify(sessionId)})`);
    await begin();
  }
}

({ ready, task })[process.argv[2]]();
