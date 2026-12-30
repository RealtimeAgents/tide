# Connect an agent

An agent is a program of its own, in any language. For each episode tide starts the desktop with the
task on it, opens a small HTTP server on this machine, and gives the agent its address. The agent
asks for the screen, sends mouse and keyboard actions, and hears when the episode is over. tide
keeps the time, performs the actions and scores the result.

An agent that speaks MCP needs none of the code below: see [Over MCP](#over-mcp).

## Start from an example

[`examples/turn_agent.py`](../examples/turn_agent.py) is a whole turn-based agent in about 60 lines
of standard Python. Copy it and put your model into `decide`.
[`examples/streaming_agent.py`](../examples/streaming_agent.py) does the same for the
[streaming rules](#streaming), where the screen keeps coming while the agent thinks.

[Set tide up](get_started.md#install), and in its checkout run
[the example task](write_a_task.md#the-example):

```bash
uv run tide run --task examples/tasks/tea \
  --agent examples/turn_agent.yaml
```

For the tasks of [Realtime-Bench](get_started.md#the-tasks-of-realtime-bench), with a
[checkout of tide](get_started.md#use-a-checkout-of-tide) beside it, run it in Realtime-Bench's folder with
`--bench realtime-bench --task nibbles_level1_eat3` in place of `--task examples/tasks/tea`, and
`../tide/examples` in place of `examples`.

The card is a small YAML file that says who the agent is; its fields are in
[Run another agent](evaluation.md#run-another-agent).

To start the agent yourself, in a debugger for instance, let tide only serve the episode:

```bash
uv run tide serve --task examples/tasks/tea --agent examples/turn_agent.yaml
# tea  Interface: http://127.0.0.1:7015 TOKEN
python examples/turn_agent.py http://127.0.0.1:7015 TOKEN
```

## Address, token and version

tide starts the agent with the command you give, in the directory `tide` runs in, and fills in
`{address}`, `{token}` and, if you use them, `{run_dir}`, `{agent_dir}` and `{card}`
([what they are](evaluation.md#run-an-agent)). Address and token are good for one episode. The
server listens on 127.0.0.1 only.

Every request carries two headers:

```text
Authorization: Bearer TOKEN
Realtime-Protocol-Version: 0.1.0
```

The version is the one your agent was written for. tide plays with every version that has the same first
two numbers, here 0.1. Within them messages may gain fields, so **ignore fields you do not know**. With
other numbers every request gets status 400, whose `detail` says whether to update the agent or tide, and
the run does not count.

| Call | Body | Answer |
| --- | --- | --- |
| `GET /sheet` | | The task sheet: the goal and the rules |
| `POST /look` | `{}`, or how far you have got | A frame, or the end |
| `POST /act` | An action | What came of it, or that it was received |
| `POST /cancel` | Streaming only | What was cancelled |
| `WS /notices` | | The end, pushed as it happens; optional |

Bodies and answers are JSON, and a field that does not apply is left out, never `null`. The answers to
looks and acts say in `kind` what they are.

Looks and turn-based acts wait for something to happen, so give your HTTP client a long timeout, or
none.

The exact form of every message is in [`tide/protocol`](../tide/protocol). This prints it as JSON
Schema:

```bash
uv run python -c \
  "import json; from tide.protocol.schema import json_schema; print(json.dumps(json_schema(), indent=2))"
```

## The task sheet

Read `/sheet` first. It starts nothing: the clock starts at the first look. This is the example task's:

```json
{
  "protocol_version": "0.1.0",
  "seat_id": "seat-0",
  "task": {"goal": "Switch the kettle on", "category": "realtime", "user_speaks": true},
  "rules": {"mode": "turn_based", "clock": "wall", "env_fps": 10, "ended_by": "referee"},
  "screen": {"width": 1920, "height": 1080},
  "frames": {"input_fps": 10, "observation": "screenshot"},
  "actions": {"types": ["click", "key", "..."], "per_turn": 100},
  "limits": {"time_s": 90},
  "timeouts": {"first_look_s": 120, "next_look_s": 300, "exit_s": 10}
}
```

The groups are always there. A field in them is there only where it applies.

| Field | Meaning |
| --- | --- |
| `task.goal` | What to do, in words |
| `task.category` | The [kind of task](reference.md#task-categories) |
| `task.user_speaks` | `true` when the user goes on speaking while the episode runs: `goal` is then the first thing they ask, and the rest comes as [`user_messages`](#a-frame) |
| `task.user_answers` | `true` when the user [can be asked](#ask-the-user) for what they have not said |
| `rules.mode` | `turn_based` or `streaming` |
| `rules.clock` | `wall`: the world runs on while you think. `token`: it moves by the output tokens you report. `paused`: it stands while you think |
| `rules.tempo` | How many seconds of the world pass in a real one, when the run [sets its speed](evaluation.md#change-the-worlds-speed) |
| `rules.tokens_per_frame` | How many output tokens one frame lasts, on the [token clock](evaluation.md#choose-a-clock) |
| `rules.env_fps`, `rules.ended_by` | How often tide reads the task's state, and who ends the episode: tide, the `referee`, or the `agent` too, [by saying that it has finished](#actions) |
| `screen` | `width` and `height` of the desktop |
| `frames.input_fps` | How many frames a second there are for the agent (default: 1; [10 in task folders](evaluation.md#pace-of-task-folders), turn by turn) |
| `frames.observation` | What a frame carries beside the picture, as your card asks |
| `frames.per_look` | How many frames [a look may bring](evaluation.md#give-several-frames-per-look), the older ones in the frame's `earlier`; absent when it brings one |
| `actions.types` | The [actions](#actions) the task offers |
| `actions.keys` | The keys the task is played with; absent when any key will do |
| `actions.per_turn` | How many actions one turn [may list](evaluation.md#several-actions-in-one-turn); absent when it takes one |
| `limits` | What ends the episode in good order: `time_s`, the seconds of the world that the task has, and `actions` and `cost_usd` when the run [sets them](evaluation.md#limit-the-actions-or-the-cost) |
| `timeouts` | How long you may take, in real seconds: `first_look_s` to the first look, `decision_s` for one decision, `next_look_s` from a result to the next look, `exit_s` to exit [after the end](#at-the-end). Past one of the first three [the run is invalid](#what-ends-an-episode) |
| `seat_id` | Which player you are. There is only one so far, and nothing asks for it |

If your agent cannot play what the sheet says, such as the other `mode`, let it print why and exit
before its first look.

## A frame

```json
{
  "kind": "frame",
  "frame_id": "...",
  "cursor": "1",
  "captured_at": {"seconds": 0.21, "domain": "episode"},
  "remaining_s": 89.8,
  "screenshot": {"encoding": "jpeg", "data": "...", "sha256": "...", "source": "inline"},
  "geometry": {"image_size": [1920, 1080], "screen_size": [1920, 1080], "capture_bbox_screen": [0, 0, 1920, 1080]}
}
```

- `screenshot.data` is base64 in the URL-safe alphabet (`-` and `_`). The picture is the whole desktop
  at full size, a **JPEG** of high quality (95, with full color resolution, so small coloured text
  stays clean) of up to about half a megabyte. Name it `image/jpeg` when you hand it to your model. If you
  make it smaller, scale the model's coordinates back: **actions take desktop pixels**.
- `captured_at.seconds` counts from the start of the episode, and `remaining_s` is the time that was left
  when the picture was taken.
- `frame_id` says which picture this is. An action names it.
- `cursor` says how far you have got. Every frame a look brings has a new one, also when it is the same
  picture again. The next look names it.
- `user_messages` holds what the user said since, each with its `text` and a `message_id`. Treat it as
  part of the goal, or as the next one. The sheet says `user_speaks` where a task is a conversation; a
  few others have a user who speaks up in the middle, too.
- `geometry` says which part of the screen the picture shows, and `sha256` is that of the picture's bytes.
  You need neither to play. `tick` may be there too, tide's own count of time.
- `page` lists the page's controls when your card says `observation: som` or `som_controls`. tide then
  reads them before and after each picture, and takes the picture again when they differ, so frames
  come later than at `observation: screenshot`.

## Sound

An agent whose [card](evaluation.md#run-another-agent) says `hears: true` hears what the desktop plays, in every
task, as a person at the computer does. Its sheet says `"channels": ["hear"]`, and a frame brings what was played
since the frame before:

```json
"sound": {
  "encoding": "wav", "started_at": {"seconds": 5.6, "domain": "episode"}, "seconds": 3.1,
  "source": "inline", "sha256": "...", "data": "..."
}
```

- It is a WAV of 16 kHz, one channel, 16 bits, base64 in the URL-safe alphabet as the picture is. It begins
  with the first sound and ends with the last, up to the moment the frame was made; without `sound` it was silent.
- **Nothing is lost while you think.** After half a minute the next frame has all of that half minute, about 1 MB. A
  sentence may be cut in two, with its rest in the next frame.
- In streaming every look brings what came since the cursor it names, also with the same picture.
- [Over MCP](#over-mcp) it comes as an `audio/wav` block beside the picture.

A few tasks cannot be done without: a voicemail, a podcast, a meeting. They [say so](write_a_task.md), and an agent
that does not hear is refused there before anything starts.

It works on Linux, in tide's own sandbox, on the wall clock without a tempo. Where there is no sound yet, on a Mac, in
a virtual machine of the task's own and on the page a person plays on, the sheet has no `channels`, and a task that
needs hearing is refused. The film of a run with sound has it, and `sound.wav` lies in the run's folder, `{run_dir}`.

## Look, act, look

The calls are the same under both rules; only when they answer differs.

- **The first look** is `POST /look` with `{}`. It starts the clock.
- **Every later look** names the cursor of the last frame you have: `{"after": "1"}`. It says "I have
  everything up to there", and waits for what comes after.
- **An action** names the frame you decided it on:

  ```json
  {
    "action_id": "a-0",
    "action": {"type": "click", "parameters": {"x": 640, "y": 400}},
    "frame_id": "THE FRAME'S frame_id"
  }
  ```

  You choose the `action_id`. It has to be new for every action of the episode.
- **What came of it** looks like this:

  ```json
  {"kind": "settled", "action_id": "a-0", "execution": {"status": "applied"}}
  ```

- **The end** is `{"kind": "ended"}`, as the answer to any look or act.

An action may carry more, all of it optional:

| Field | Meaning |
| --- | --- |
| `usage` | What the agent used: `output_tokens`, those of this action, which the token clock needs; `spent_usd`, the US dollars spent on the episode so far, which a cost limit needs |
| `status`, `status_reason` | How your model did: `normal`; `format_broken` when its reply was no valid action, which turn-based then runs as a wait; `fault` when the agent itself failed, which ends the run as invalid, with `status_reason` as the reason. With the last two send a `no_action` |
| `reply_id` | Streaming: the reply of the model that the action belongs to, so that you can cancel it whole |

### When the connection breaks

- **A look:** send it again **with the same cursor**. What the lost answer had comes again: the results,
  and what the user said. Do not send `{}`: it says that you received everything sent so far, and what
  you missed is gone.
- **An act:** send the same action again with the same `action_id`. It runs once, and you get its state
  or its result, also after the end.
- **Nobody answers any more:** try a few times over some seconds, then exit. tide closes the server 10
  seconds after the end, so the answer you lost may have been the end.

### When a request is wrong

A request tide cannot use gets status 400, and nothing has happened. Correct it and send it again, an act
with the same `action_id` if you like, or do something else:

```json
{"kind": "request_invalid", "reason": "malformed", "detail": "..."}
```

| `reason` | What is wrong |
| --- | --- |
| `malformed` | A field is missing, unknown or of the wrong kind; `detail` says which |
| `unknown_frame` | The action names a frame that no look brought you, or one of a frame's `earlier` |
| `unknown_cursor` | The look names a cursor that no answer had |
| `not_acted_yet` | Turn-based: you ask for what comes after a frame before you acted on it |
| `already_acted` | Turn-based: the frame has had its action, whose id is in `detail` |
| `action_id_conflict` | The `action_id` was used for something else |
| `one_action_per_turn`, `too_many_actions` | The sheet allows no list of actions, or no such long one |
| `end_in_a_list` | A `done` or a `fail` that ends the episode goes on its own |
| `cancel_not_turn_based` | There is nothing to cancel in a turn-based episode |
| `protocol_version` | The agent or tide has to be [updated](#address-token-and-version) |

Treat a `reason` you do not know the same way: nothing has happened. The status is 401 when the token is
wrong, 404 or 405 for a call that is not in the table above, and 504 (`environment_fault`) when tide itself
could not answer: the run is then invalid.

An action that the task's rules do not allow is no wrong request. It is answered with status 200, as
[`rejected`](#what-came-of-an-action).

## Turn-based

One frame, one action, one answer:

1. Look: `POST /look` with `{}`. It brings a frame, say with the cursor `1`.
2. Decide, and act on that frame. The call answers with what came of the action, once it has run and the
   next step of `input_fps` has come: at 1 frame a second that can take a second.
3. Look again with `{"after": "1"}`. It brings the next frame, taken after your action.
4. Go on from 2 until a look or an act answers `{"kind": "ended"}`.

A look with `{}` before you act returns the same frame. To let a turn pass, send the action
`{"type": "no_action"}`; to let time pass, `wait`. If the sheet has `actions.per_turn`, `action` may be
`{"type": "list", "actions": [...]}`. The answer then also has `executions`, one result for each action,
and `execution` is that of the action the list stopped at.

After a 400 to an act the frame still waits for its action. Correct it, or send a `no_action` to get the
next frame.

## Streaming

With `mode: streaming` the world, the frames and your actions go on side by side.

- **Look** with the last cursor. The look answers when there is a newer frame, a result, a message or the
  end, and brings the newest frame there is: the same one again when it was not a frame that ended the
  wait. It also brings `results`, a list of what came of the actions that finished since, each as in
  [Look, act, look](#look-act-look); it may be empty. With `{}` it answers at once. Have one look open at a time; acts and cancels go through meanwhile.
- **Act** at any time, on a frame a look gave you. The answer, `{"kind": "received", "action_id": "..."}`,
  comes at once, and the result with a later look. One action at a time: there are no lists. What never
  waits to run is answered with its result at once, and no look brings that again: a `no_action`, and an
  action of a reply you have cancelled.
- One action runs and one more waits behind it. **A newer action takes the waiting one's place**, which
  then did not run, with the reason `superseded`. A `wait` does nothing here: time passes anyway.
- **Cancel** with `POST /cancel` and `{"action_ids": ["a-7"]}`. The answer lists what was `cancelled` and
  under `started` what it was too late for: actions that run or are over. An id you have not sent yet is
  cancelled too, and does not run when it comes. If you give your actions a `reply_id`,
  `{"reply_id": "..."}` cancels all of that reply, also those that arrive later: they are answered as
  `not_run`, `cancelled`.
- **At the end** a look brings no more results. To learn what became of your last actions, send them again.

## Actions

| `type` | `parameters` (`?`: optional) |
| --- | --- |
| `click` | `x?` `y?` `button?` `modifier?` |
| `right_click`, `double_click`, `triple_click` | `x?` `y?` `modifier?` |
| `move` | `x` `y` `duration?` |
| `drag` | `x1?` `y1?` `x2` `y2` `duration?` `button?` `modifier?` |
| `mouse_down`, `mouse_up` | `x?` `y?` `button?` `duration?` |
| `scroll` | `dx` `dy` `x?` `y?` `modifier?` |
| `type` | `text` |
| `key` | `key` or `keys`, `repeat?` (1 to 100) |
| `hold_key` | `key` or `keys`, `duration?` (default: 1) |
| `key_down`, `key_up` | `key` or `keys` |
| `wait` | `duration?` (default: 0) |
| `no_action` | None, and no `parameters` either. Always allowed; the sheet does not list it |

- **Points** are desktop pixels from the top left. Without one, the action happens where the pointer is.
- **`button`** is `left`, `middle` or `right`. **`modifier`** is held during the action: `shift`, `ctrl`,
  `alt`, `super`, or several joined by `+`.
- **`duration`** is in seconds, 10 at most. For the mouse it is how long the pointer takes to get there.
- **`scroll`** counts notches of the wheel, in whole numbers, 5,000 at most. Positive `dy` scrolls
  **up**, negative down; positive `dx` scrolls right.
- **`text`** has at most 131,071 bytes in UTF-8, and what would take longer to type than 110 seconds is
  refused: more than about 40,000 letters, or 5,000 Chinese characters.
- **Keys** are single characters or names: `enter`, `escape`, `tab`, `space`, `backspace`, `delete`,
  `insert`, `home`, `end`, `pageup`, `pagedown`, `arrowleft`, `arrowright`, `arrowup`, `arrowdown`, `f1`
  to `f12`, `ctrl`, `shift`, `alt`, `meta`. Upper or lower case is the same, and usual short forms such
  as `esc`, `return` and `left` work too, and so do X11's names, such as `comma`, `minus`, `plus` and
  `Page_Up`. [On a Mac](evaluation.md#on-a-mac) `meta` is Command and `alt`
  Option. Join a combination with `+` (`ctrl+a`), or list it in `keys`
  (`["ctrl", "a"]`). The `+` character itself is typed, or pressed as `plus`.
- **`hold_key` does not wait.** The keys go down, the call answers, and they come up by themselves after
  `duration`; you can act meanwhile. A held key repeats like a real one, after half a second.
  `key_down` takes letters, digits and the names above, no punctuation.

No action ends the episode, and a `done` or a `fail` runs as a `wait`, unless the task sheet has
`rules.ended_by: agent`. Then the task is judged once the agent has finished: send `done`, or `fail` when it
cannot be done, on its own and not in a list. In streaming it counts once the actions before it have run. Look again
afterwards: the user may go on with the next part of the work.

### Ask the user

Where the task sheet has `task.user_answers: true`, the user knows more than they said. Ask in words, in place of an
action and not in a list:

```json
{"action_id": "a7", "frame_id": "f12", "action": {"type": "ask", "parameters": {"text": "Which office is the invoice for?"}}}
```

It runs as a `wait` and counts as an action. The answer comes some seconds later like everything that a user says, in
`user_messages` of a frame or as a notice. Anywhere else an `ask` is a `wait` that nobody hears.

### What came of an action

`status` is one of three:

| `status` | Meaning |
| --- | --- |
| `applied` | It ran. `ran_instead`, if it is there, is the wait that ran in place of a `done`, a `fail` or a reply that was no valid action, as an action with `type` and `parameters` |
| `rejected` | The task's rules do not allow it, and `detail` says why: a browser shortcut, a click outside the page, a key the task does not take. So is what no desktop can do, such as a point beyond ±32,767. It counts as an action |
| `not_run` | Nothing ran, and `reason` says why |

| `reason` | Meaning |
| --- | --- |
| `superseded` | Streaming: a newer action took its place while it waited |
| `cancelled` | You cancelled it, or its reply |
| `after_rejected` | An action of a list, after one that was rejected |
| `no_action` | You sent a `no_action`, or in streaming a reply that was no valid action |
| `task_ended`, `time_limit`, `tick_limit`, `action_limit`, `cost_limit` | The episode was over first |
| `invalid_run` | The run became invalid |

The status will stay one of these three. **There may be more reasons later**, here and where an episode
ends. Treat one you do not know as what it stands with: the action did not run, or the episode is over.

## What ends an episode

These are ordinary ends. The episode is scored on how the task stands at that moment:

| `cause` | `reason` | |
| --- | --- | --- |
| `task` | | The task is over: solved, lost or out of its own time |
| `limit` | `time_limit`, `tick_limit` | `limits.time_s` has passed; `tick_limit` on the token clock and the paused one |
| `limit` | `action_limit`, `cost_limit` | `limits.actions` or `limits.cost_usd` is used up |

These make the episode invalid (`cause` is `invalid_run`). It is not scored, and a report counts it as an
error, with this reason:

| What happened | Limit | Reason |
| --- | --- | --- |
| No first look after `tide run` started the agent; reading the sheet is not enough | `first_look_s`: 120 s | `agent_start_timeout` |
| The agent exited before the end, with whatever code | | `agent_exited` |
| The program that the command names is not there, or cannot be run | | `agent_not_started` |
| A turn-based decision took too long, on the token clock or the paused one | `decision_s` | `generation_watchdog_timeout` |
| No look came after a turn-based result, on any clock | `next_look_s`: 300 s | `feedback_confirm_timeout` |
| An act without `usage.spent_usd`, in a run with `limits.cost_usd` | | `missing_cost` |
| An act without `usage.output_tokens`, in a run on the token clock | | `missing_output_token_usage` |
| The agent reported a failure of its own: a `no_action` with `"status": "fault"` | | Its `status_reason` |

The seconds here are real ones. On the wall clock a slow decision breaks no rule; it only uses up
time. `tide run` also ends a trial that takes too long as a whole: after 10 minutes, 25 for a task given by its folder, and the time the
play can take, which on the other two clocks is 36 seconds for each second of `limits.time_s`, and never
before 15 minutes. `tide serve` has no such limit, and waits for the first look as long as you like.

## At the end

The first `{"kind": "ended", "cause": "..."}` is the end, whether a look, an act or `/notices` brings
it. Stop calling your model, write your own files, and exit. tide gives the agent `exit_s`, 10
seconds, then closes the server, sends SIGTERM to the agent's process and all it started, and kills
what is left 10 seconds later. How the agent exits no longer changes the result.

- **Do not exit early**, even when your model thinks it is done: tide ends the episode.
- **`/notices`** is a WebSocket (`ws://` and the same address) that takes the same two headers. It
  pushes the end, so that an agent that is thinking need not wait for its next call to hear of it. In
  streaming episodes it also pushes what the user says, as it is said:
  `{"kind": "user_message", "message_id": "1", "text": "..."}`. The next look brings the same message
  again; the same `message_id` is the same message. Open it only if you read it.
- **Your output** goes to `agent.log` in the [episode's directory](evaluation.md#view-results), beside
  `access_log.jsonl`, with the time and the answer of every request but malformed ones and those without a
  valid token or version.
- **Tokens and cost** go into `{agent_dir}/usage.jsonl`, one line per call of your model, if you want them in
  the reports: [the agent's usage file](reference.md#the-agents-usage-file).

## Over MCP

The same address with `/mcp` at the end is an MCP server (Streamable HTTP), with the same token and
without the version header. It gives the model the tools `task`, `look` and `gui_action`; turn by
turn, where the sheet has `actions.per_turn`, also `gui_actions`, which takes several actions at
once; in streaming episodes `cancel`; `finish` where the agent ends the episode; and `ask_user`
where the user answers. tide numbers the frames, scales coordinates and looks again after each
action or list.

[`examples/mcp_agent.py`](../examples/mcp_agent.py) is a whole agent of this kind in about 50 lines: copy it and put
your model into `decide`. For a finished one, `examples/` has a script and a card each for Claude Code and Codex. Set-up
and what such an agent cannot play: [Connect an agent through MCP](evaluation.md#connect-an-agent-through-mcp).
