// control.js ready | task: wait until Opensky takes tasks, or give it the task and wait for its end.
//
// Opensky has no way in for other programs. Its bar is a web page, though, so this calls, through
// Chromium's debugging port, what the bar's own text field and settings call (app/bar.js).

const { setTimeout: sleep } = require("node:timers/promises");

// Run `code` in the bar and return its value; what it logs is printed as it comes.
async function inBar(code) {
  const pages = await (await fetch("http://127.0.0.1:9222/json/list")).json();
  const bar = pages.find((page) => page.url.endsWith("/app/bar.html"));
  if (!bar) throw Error("Opensky shows no bar");
  const socket = new WebSocket(bar.webSocketDebuggerUrl);
  const { result, exceptionDetails } = await new Promise((resolve, reject) => {
    const send = (id, method, params) => socket.send(JSON.stringify({ id, method, params }));
    socket.onopen = () => {
      send(1, "Runtime.discardConsoleEntries"); // an earlier task's
      send(2, "Runtime.enable");
      send(3, "Runtime.evaluate", { expression: code, awaitPromise: true, returnByValue: true });
    };
    socket.onmessage = ({ data }) => {
      const { id, method, params, result } = JSON.parse(data);
      if (method === "Runtime.consoleAPICalled") console.log(params.args[0].value);
      if (id === 3) resolve(result);
    };
    socket.onclose = () => reject(Error("Opensky quit"));
  });
  socket.close();
  if (exceptionDetails) throw Error(result.description);
  return result.value;
}

async function ready() {
  const model = JSON.stringify(process.env.TIDE_MODEL);
  let missing;
  for (let i = 0; i < 60; i++) {
    try {
      // Its own check takes a test picture; Voice fails there without the microphone. The model list
      // needs the account.
      missing = await inBar(`(async () => {
        const checks = await sky.invoke("testAccess");
        const models = await sky.invoke("models");
        return [
          ...checks.filter((c) => !c.ok && c.name !== "Voice").map((c) => c.name + ": " + c.detail),
          ...(models.some((m) => m.id === ${model}) ? [] : ["The account has no model " + ${model}]),
        ];
      })()`);
      if (!missing.length) return console.log("ready");
    } catch (error) {
      missing = [error.message];
    }
    await sleep(1000);
  }
  console.log("Opensky takes no tasks:", missing.join("; "));
  process.exitCode = 1;
}

async function task() {
  const end = await inBar(`new Promise((resolve) => {
    const mine = (window.request = {});
    sky.on("ui", (name, data) => {
      // Opensky drops what it works on for a newer request.
      if (window.request !== mine) resolve({ kind: "dropped", text: "for a newer request" });
      else if (name === "status") console.log(new Date().toISOString() + " " + data);
      else if (name === "end") resolve(data);
    });
    sky.send("command", ${JSON.stringify(process.env.TIDE_INSTRUCTION)});
  })`);
  console.log(JSON.stringify(end));
}

({ ready, task })[process.argv[2]]();
