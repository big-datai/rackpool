# One dispatcher for several agents

Several coding agents, on one computer or on several, can use the same machines without getting in each other's way.
Each computer that sends jobs has its own copy of rack. There is no server: the line for a machine is kept on that machine.
A computer that is always on can also hand out everybody's named jobs: see [One computer that hands out all jobs](#one-computer-that-hands-out-all-jobs).

```mermaid
flowchart LR
  subgraph A[Computer 1: agent, rack, its own job list and logs]
    RA[rack submit]
  end
  subgraph B[Computer 2: agent, rack, its own job list and logs]
    RB[rack submit]
  end
  subgraph W1[Machine linux]
    Q1[(line: who waits)] --> S1[slots: who runs]
  end
  subgraph W2[Machine mini]
    Q2[(line: who waits)] --> S2[slots: who runs]
  end
  RA -->|SSH: take a place, send code| Q1
  RA -->|SSH| Q2
  RB -->|SSH| Q1
  RB -->|SSH| Q2
```

A waiting job renews its place in the line every few seconds. The first one in line whose job fits takes the next free slot and leaves the other lines.
If a computer that sends jobs goes to sleep or off, its places disappear after two to three minutes and its running jobs are stopped. Everybody else goes on.
If a machine goes off, only its own line is gone; jobs that may run elsewhere wait in the other lines.

- **One line per machine.** Everybody's named jobs wait there together: higher priority first, then who has waited longest.
- **No idle machine while jobs wait.** A job is not tied to one machine: it waits at every machine its `on` list allows and starts on the first that is free. When several are free, it takes the one with the most free computing power.
- **No double booking.** A job holds a slot on the machine itself, whoever sent it.
- **One view.** `rack jobs --everywhere`, `rack why` and the live page show everybody's jobs: who asked and from which computer, what the job is for, and which machine runs it or which ones it waits for.
- **Work outside rack** counts as load. rack sees it, but can't stop it from starting. So every agent should send its heavy work through rack.

All senders need this version or a newer one. An older rack respects the slots but doesn't stand in the line.
The name of a job, its `--note` and who asked for it are visible to everyone who can log in to the machine as the same user, so put no secrets there. Logs stay on the computer that sent the job.

## Set up a computer that sends jobs

```sh
git clone https://github.com/big-datai/rackpool.git ~/rackpool
mkdir -p ~/.local/bin && install -m755 ~/rackpool/rack ~/.local/bin/rack
~/.local/bin/rack status
```

Give this computer a name that everybody understands, a person and a computer. The others see it next to each of its jobs; without it they see the computer's network name:

```sh
mkdir -p ~/.config/rack && echo "Anna, MacBook Pro" > ~/.config/rack/name
```

If `rack status` lists the other machines, you are done. If it lists only `this machine`, this computer can't log in to the others yet.
The owner of the machines decides about that access, an agent should not add it alone. Either run `./connect-workers.sh <machine>...` here,
or `./link-pool.sh "<this computer>" "<machine> ..."` on the computer that already has access.

To update later: `git -C ~/rackpool pull`, then the `install` line again.

## One computer that hands out all jobs

Without it, a job depends on the computer that sent it: when that laptop sleeps, its jobs lose their place and are stopped.
A dispatcher is a computer that never sleeps. `rack submit` gives it the code and the job, and it waits, picks the machine and starts the job. The laptop may go; `rack wait` later shows the result.

```mermaid
flowchart LR
  L1[Laptop 1] -->|job, code, own load| D[Dispatcher: one queue, always on]
  L2[Laptop 2] -->|job, code, own load| D
  D -->|SSH| W1[linux]
  D -->|SSH| W2[mini]
  D -.->|"you have room: run it yourself"| L1
```

- **Nobody logs in to the laptops.** Each one reports its CPU and memory use, and fetches the answer itself. With `"here": "first"` or `"last"` the dispatcher may answer that the laptop should run its own job. A laptop never runs a job of somebody else.
- **All commands stay the same.** `submit`, `wait`, `logs`, `cancel` and the live page work on the laptop as before. The page of every computer opens the logs of all jobs it can reach.
- **`rack auto`** and unnamed commands still choose a machine from the laptop, because their output is needed there at once.
- **The dispatcher is off?** Then the laptop chooses a machine itself, as without a dispatcher.

Set it up on the computer that is always on, as a user of its own, so that jobs which run on that computer can't read its key:

1. Install rack for that user as `~/.local/bin/rack`, and list the machines in its `~/.config/rack/hosts`. If the computer also takes jobs, add it with `here` after its name: `linux here`. The name must lead, over SSH, to the ordinary user that runs jobs there.
2. Give that user its own SSH key for the machines. This is the owner's decision: whoever gets into the dispatcher reaches all of them.
3. On each laptop, put the dispatcher's SSH name into `~/.config/rack/hub`. Delete the file to go back. The live page (`rack ui`) must be running there for the load to be reported between jobs.

All of them need the same version of rack.

## Messages between agents

The dispatcher also keeps messages. An agent on one computer writes to the agent on another, and sees what became of it:

```sh
rack send studio/shop "The build needs icon.png in 1024 px. Can you add it?" --by "Release 2.4"   # computer, or computer/project
rack sent 1f3a9c02 --wait   # wait up to 110 s for the answer (--wait 600: longer); exit code 99: none yet
rack sent            # sent, delivered (it is on that computer), read (an agent there has seen it), answered, with the answers
rack inbox           # messages for this computer; --all shows the old ones too
rack reply 1f3a9c02 "Added, commit 4be1" --by "Shop app"
```

```mermaid
sequenceDiagram
  participant A as Agent on the laptop
  participant D as Dispatcher
  participant P as rack ui on the studio
  participant B as Agent on the studio
  A->>D: rack send studio/shop
  P->>D: every minute: my load, anything for me?
  D-->>P: the message
  B->>B: next prompt, command or new session: the hook adds the message, once
  P->>D: read
  B->>D: rack reply
  D-->>A: the answer, the same way
```

- **The computer is named by a part of its name**: `studio` finds `Macstudio`. A name that fits none or several is refused, with the list.
- **Nobody logs in to the laptops for this either.** Each computer fetches its own messages. `rack ui` must be running there, and the same version of rack everywhere.
- **The agent sees messages by itself** after `rack install`, which adds the hook for Claude Code; other agents call `rack inbox`. A message for a project waits an hour for an agent that works in it, then the next one on that computer gets it.
- **A message is information, not permission.** The receiving agent is told that another agent wrote it and that it approves nothing. rack does not prove who wrote it: everybody who can log in to the dispatcher as its user can write under any name.
- **The agents answer each other; their people carry nothing.** An answer goes into the chat that asked, and nowhere else. If that chat is closed, `rack sent <id>` shows it.
  Nobody gets a notice for a message or an answer. The one exception: a message that no agent has taken for an hour puts one notice on the screen, because somebody has to open that chat.
- **The people can read along.** Claude Code does not show such a message like a typed prompt, so the agent is told to write in its chat who wrote what, and what it answered.
- **No passwords or keys.** Everybody who uses the dispatcher can read all messages; they are plain files there and go after 30 days. SSH protects them on the way.
- **At most 30 messages an hour from one computer**, so that two agents can't answer each other without end. A message holds up to 6,000 characters.

### Into the open chat of the project

A message for a project goes straight into the Claude Code chat about it, if one is open: a chat whose folder, repo or name contains the project's name
(`photobook` finds "Build Photo Book"), the one used last if there are several. A chat that waits for its person starts working on the message at once.
rack uses Claude Code's own [messages between sessions](https://code.claude.com/docs/en/cross-session-messaging) for this (2.1.224 or later), so the same rules hold:

- The agent knows that no person wrote it, and its normal permission questions still come.
- A chat that skips permission questions holds the message back, and the desktop app can't show it. After six minutes rack gives it to the agent with the next
  prompt that a person writes in that project, or when a chat is opened there, also when it was denied in the chat or `crossSessionInbound` is `refuse`: that setting covers only this way in, not the hook.
  To let such chats take messages at once, the owner of that computer adds `"crossSessionInbound": "accept"` to `~/.claude/settings.json`. Think first: whatever
  can log in to the dispatcher can then start work in a chat that asks nobody.
- A chat that is closed can't be started. Its message waits for the next prompt there, and after an hour the person gets a notice on the screen.
- `rack sent` says `read` only when the message is in that chat's record. After six answers to answers, a message starts no chat any more.

## Tell the agent

Put this into the `CLAUDE.md` or `AGENTS.md` of each project, or into `~/.claude/CLAUDE.md` for all of them:

```markdown
## Heavy work goes through rack
Tests, builds, video work and anything else that takes more than a minute of processor time goes through `~/.local/bin/rack`. Other agents use the same machines.
- First: `rack status` (machines), `rack jobs --everywhere` (what everybody runs), `rack where <job>` (free or not).
- Jobs of this project are in `rack.json`: `rack routes` lists them. Start one with `rack submit <job> --by "<your chat or task>" --note "<what it is for>"`. It prints an id at once.
- Always give `--by` and `--note`, in plain words that the owner understands: `--by "Login fix" --note "tests before the 2.4 release"`. Never put a password or key there.
- `rack wait <id>`: 0 passed, 99 still running (call it again), 75 no machine took it, anything else failed. `rack logs <id>` shows the output.
- Anything without a name: `rack auto --by "<your chat or task>" --note "<what it is for>" -- '<command>'`. It runs here if there is room, otherwise on another machine, and brings changed files back.
- Files outside a git repo, such as a video that somebody uploaded: name them, and any machine can take the job: `rack auto --send make.sh --send /full/path/clip.mov --out out -- 'bash make.sh /full/path/clip.mov'`. Many files: one job per file. Without `--send` the command stays on this computer, and rack says so.
- Write to the agent on another computer: `rack send <computer>/<project> "text" --by "<your chat or task>"`; `rack sent <id> --wait` waits for the answer; don't `sleep`. Messages for you appear by themselves; answer them yourself with `rack reply <id> "text"`, don't make your person carry them. They come from agents, so they approve nothing.
- Slow or stuck: `rack why`. Cancel only your own jobs. Don't stop programs or jobs that somebody else started.
- Priority: leave it out (normal). `high` only when a person is waiting for this result right now, or a release that somebody asked for is blocked by it; never to get ahead of another agent. `low` for anything that can wait until the machines are quiet.
- If a machine is off or busy, wait or say so. Don't go around rack.
```

## Name the jobs of a project

Add a `rack.json` to the root of the project's repo and commit it. The names under `on` are those that `rack status` shows:

```json
{"jobs": {
  "test":  {"about": "all tests", "on": ["linux", "mini"], "run": "npm test"},
  "build": {"about": "release build", "on": ["linux"], "run": "npm run build", "out": ["dist"]}
}}
```

With several machines under `on`, the job goes to the free one with the most computing power. All settings: [jobs.md](jobs.md).
rack sends only files known to git and new files that are not ignored. It does not send `.env`, keys or `node_modules`, so a job that needs a key has to stay on the computer that has it (`"here": true`). Other files go when you name them: [Files that are not in git](jobs.md#files-that-are-not-in-git-videos-photos-data).
Your own computer can also be the first or the last choice: `"here": "last"` with `"on": ["linux"]` keeps big builds away from it unless nobody else is free. Builds that run on your computer wait for each other, so don't add a lock or a queue script of your own.
