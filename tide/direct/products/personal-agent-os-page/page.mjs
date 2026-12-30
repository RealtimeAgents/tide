// page.mjs HANDS_MODEL: keep the product's page command ready on the page that Chrome has open, and say to it what
// run.sh brings. start.sh leaves this behind.
//
// Started by itself the command needs some seconds until it can be told anything, and it asks its questions at a
// terminal, or answers them with --yes, which it takes only in a browser of its own. It is a module, too: so this
// begins its talk as soon as the page is there, says the sentence when it comes, and takes the questions to tide's
// user. What it would hand to the assistant behind it, the command itself declines.
import { execFile } from "node:child_process";
import { createServer } from "node:http";
import { homedir } from "node:os";
import { text } from "node:stream/consumers";
import { setTimeout as sleep } from "node:timers/promises";
import { promisify } from "node:util";

const PORT = 9230; // of the Chrome of the task's desktop
const inbox = homedir() + "/pa-framework/projects/voice-inbox";
const { livePage, stopOnSignals } = await import(inbox + "/scripts/live-page.mjs");
// It would load this only once it has the page.
await import(inbox + "/dist/live-mode-route.js");

const command = {
  port: PORT,
  settings: { model: process.env.TIDE_MODEL, hands_model: process.argv[2], provider: "plan" },
  log: "/logs/agent/personal-agent-os-page/log.jsonl",
  warm: 0, // it gets ready while nobody says anything; a sentence that comes sooner need not wait
  print: (line) => console.log(new Date().toISOString(), line),
  async answer(question) {
    const { stdout } = await promisify(execFile)(process.env.TIDE_USER, ["asks", question]);
    return stdout.trim() === "yes" ? "Yes." : "No.";
  },
};

async function pageOpen() {
  for (;;) {
    const list = await fetch(`http://127.0.0.1:${PORT}/json/list`).then((r) => r.json(), () => []);
    if (list.some(({ type, url }) => type === "page" && url.startsWith("http"))) return;
    await sleep(100);
  }
}

// A talk is over when nothing has happened for a while, and then the next one begins. What is said before that
// belongs to the same talk.
let talk;
async function begin() {
  await pageOpen();
  const begun = await livePage(command);
  command.print("ready");
  begun.done.then(() => {
    talk = begun.close().then(begin);
  });
  return begun;
}

stopOnSignals();
talk = begin();
createServer(async (sentence, reply) => {
  const words = await text(sentence);
  command.print("said: " + words);
  const { say, done } = await talk;
  say(words);
  const { shown, answers, counted, exit } = await done;
  reply.writeHead(exit ? 500 : 200).end(JSON.stringify({ shown, answers, counted, exit }) + "\n");
}).listen(homedir() + "/.pa/tide.sock");
