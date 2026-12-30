# rack

Send tests and builds to whichever of your own computers has room, and get the output, exit code and files back.

rack is one Python file with no dependencies. It needs SSH and git, and nothing runs in the background on the
other machines. It was made for a desk with a few computers on it, where one is overloaded by
coding agents while the others sit idle.

```mermaid
flowchart LR
  A[Your computer] -->|1. ask CPU, memory, disk over SSH| W[Other machines]
  A -->|2. git push your working tree as a commit| W
  W -->|3. run the job in one free slot| J[Tests or build]
  J -->|4. output, exit code, files| A
```

## What it does

- **Uses the code you have now.** Uncommitted and new files go along. Your branch and index are not touched.
- **Leaves ignored files at home.** `.env` and other git-ignored files are not sent unless a job names them.
- **Keeps machines from overloading.** Each machine has a few job slots, held by kernel file locks, so a crash frees them.
- **Queues named jobs.** `rack submit web-test` returns an id at once. Jobs wait their turn, by priority.
- **Shared by several agents and computers.** They stand in one line per machine and see each other's jobs. See [docs/agents.md](docs/agents.md).
- **Sends files, too.** A video from your phone or a folder that is no git repo goes to a free machine and comes back finished: `rack auto --send clip.mov -- ...`. Its copies are deleted there afterwards. See [Files that are not in git](docs/jobs.md#files-that-are-not-in-git-videos-photos-data).
- **Carries messages between agents.** `rack send studio/shop "..."` reaches the agent on another computer and says when it was read. See [Messages between agents](docs/agents.md#messages-between-agents).
- **Says what is wrong.** `rack why` lists stuck jobs, slow jobs and programs whose memory keeps growing. It stops nothing by itself.
- **Works for coding agents.** The job, status and queue commands take `--json`, exit codes are stable, and there is an optional Claude Code hook.

## Requirements

| | Your computer | Other machines |
|---|---|---|
| System | macOS or Linux | macOS or Linux (Windows through WSL2, not tested) |
| Needs | Python 3.9+, git, ssh, perl | an SSH server, git 2.28+, perl, and what your jobs use (node, Xcode, a JDK) |

## Install

```sh
git clone https://github.com/big-datai/rackpool.git && cd rackpool
mkdir -p ~/.local/bin && install -m755 rack ~/.local/bin/rack     # ~/.local/bin must be on your PATH
```

Turn on SSH on each other machine. Two helper scripts can do that and keep the machine awake. They only print
what they would do until you add `--apply`:

```sh
./setup-worker.sh      # on a Mac: Remote Login on, no sleep. --undo turns sleep back on
./setup-linux.sh       # on Linux: no sleep. Install the SSH server yourself: sudo apt install openssh-server
```

Then connect them from your computer. The script asks for each user name, installs your SSH key and adds the machine
to `~/.config/rack/hosts`, a file with one SSH name per line:

```sh
./connect-workers.sh mini.local linux-box.local
rack status
```

If the names in your `~/.ssh/config` already work without a password, write them into that file yourself and skip the script.

Write `off` after a name to show that machine without giving it jobs, for example while you still install things on it.

Renamed a machine? Put a line `old-name new-name` into `~/.config/rack/renamed` on each computer that sends jobs. Code whose
`rack.json` still says the old name then keeps working.

## Run something

```sh
rack auto -- 'npm test'      # here if there is room, otherwise on the next machine in turn
rack run -- 'make test'      # a clean checkout of HEAD on the machine with the most free CPU
```

`rack auto` runs the command here while CPU and memory are at or under 70%. Above that it sends the job to
another machine and copies changed files back. If you edited the same lines in the meantime, nothing is
overwritten and the result is saved as a patch. `RACK=off rack auto -- <command>` forces a local run, and an empty
`.rack-local` file in the repo root keeps that repo local.

Do you want to keep your laptop free? Write the names of the machines that should get everything first into `~/.config/rack/first`,
one per line. Every job that one of them may take then waits for them (up to 10 minutes, `rack auto` up to `--wait`), and only after
that goes to your computer or another machine. A machine that is off holds up nobody. `rack auto` keeps commands with a Mac program in
them, such as `xcodebuild`, on Macs, and tries elsewhere when a program is missing there (exit code 127).

If the repo has a `package-lock.json` and an installed `node_modules`, rack runs `npm ci` on the other machine once and
again only when the lockfile changes. Other languages use what is installed on that machine.

## Named jobs

Put a `rack.json` in the root of your repo. There is a fuller one in [examples/rack.json](examples/rack.json).

```json
{"jobs": {"web-test": {"about": "all web tests", "on": ["linux", "mini"], "run": "npm test", "max": 30}}}
```

```sh
rack where web-test          # is a machine free, how long is the queue
rack submit web-test --by "Login fix" --note "before the release"   # prints a job id at once
rack wait <id>               # the job's exit code, or 99 if it is still going after --timeout seconds (150)
rack logs <id>
rack jobs --open
rack priority <id> high
rack cancel <id>
```

A job that already passed on exactly the same files in the last 24 hours is not run again unless you add `--again`.
All settings are in [docs/jobs.md](docs/jobs.md).

## The live page

`rack ui` serves machines, jobs and logs at http://localhost:8790, on your computer only.

**Who does the jobs** shows how many jobs each machine did in the last seven days, how long they ran and waited, and how many run right now.
It adds up what every computer in the pool started, so you see whether one machine does all the work.

![The live page: four machines with CPU, memory and disk, a warning that an urgent job waits behind a less urgent one, and a list of jobs](docs/live-page.png)

*Example data.*

**Open screen** on a machine (or `rack screen <machine>`) opens its desktop here: macOS Screen Sharing, NoMachine or Remote Desktop,
whichever answers there. To choose it yourself, write `machine link` into `~/.config/rack/screens`, one per line: an `rdp://`, `vnc://`, `nx://` or
`nxs://` link, or the full path of an `.rdp` or `.nxs` file that you saved in that program. Put no passwords in it.

To start it at login on a Mac:

```sh
cp examples/local.rack.ui.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.rack.ui.plist
# remove: launchctl bootout gui/$(id -u)/local.rack.ui, then delete the file
```

## Which machine is strongest

Core counts don't tell: one new core can do the work of three old ones. `rack speed` runs the same small calculation on
every machine, about 10 seconds each, and lists them from strongest to weakest with their memory and processor. 100 points is one core
of an Intel i7-3770, a desktop from 2012. The result is kept in `~/.rack/speed.json` and shown on the live page. `rack run`,
`rack pick` and named jobs that may run on several machines then take the one with the most free power. `rack auto` still takes the
machines in turn.

Measure when the machines are quiet: `rack speed mini` repeats it for one, `rack speed --show` prints the last results.

## GitHub Actions on the same machines

If a [self-hosted runner](https://docs.github.com/en/actions/concepts/runners/self-hosted-runners) works on one of your machines, rack sees when it runs a job, counts the machine as busy and sends nothing
there until the job ends. GitHub does not know about rack, so it can still start a job next to one of rack's.

To also list those jobs on the live page and in `rack jobs --everywhere`, write the repos into `~/.config/rack/github`, one
`owner/repo` per line. This needs the [`gh`](https://cli.github.com) program, signed in. Name each runner like the machine (`mini` or `pool-mini`),
so that rack shows it under the same name. A GitHub job that itself calls rack for the machine it runs on waits for itself: don't do that.

## With coding agents

To let several agents share the machines, and for the text to put into their `CLAUDE.md`, see [docs/agents.md](docs/agents.md).
A computer that is always on can hand out the jobs of all others, so a laptop may sleep while its jobs run: [how](docs/agents.md#one-computer-that-hands-out-all-jobs).

`rack install` changes two files of Claude Code: it adds a hook to `~/.claude/settings.json` that sends test, build and
lint commands through `rack auto` and brings messages from other agents, and a short note to `~/.claude/CLAUDE.md`. The hook leaves deploys, git, migrations, dev
servers and anything on localhost alone. `rack uninstall` removes both. Other agents can call the commands directly.

## Limits

- It moves whole jobs. One job can't be split over several machines.
- rack trusts the exit code. If your test script skips tests and exits 0, rack calls that passed.
- Your own command should not exit with 213 or 214. rack uses those for "no free slot" and "setup failed".
- Slots limit the number of jobs, not the memory a job really uses.
- An `xcodebuild` that rack did not start makes that Mac count as busy.
- After a restart, a Mac with FileVault needs someone to log in before it can take jobs.
- The other machines keep a copy of your code and the last builds in `~/.rack`, so that the next job is fast. rack cleans that folder
  itself. While `rack ui` runs and a machine has less than 20 GB of free disk, what nobody used for 14 days goes, and then builds nobody used for
  a day. When a job lacks space, everything that no job uses right now can go, the oldest first, until there is enough. It deletes nothing outside
  `~/.rack`. By hand: `rack clean [machine] [--free 40]`.
- Little room on the system disk of a machine? Run `rack storage /Volumes/Disk/rack` on it, with a new or empty folder: the code, builds and caches of jobs then live in that folder on the
  other disk. When the disk is not attached, the machine gets no jobs from other computers, and nothing is written to the system disk instead. `rack storage home` undoes it.

Read [SECURITY.md](SECURITY.md) before you add a machine. The short version: only add machines you own and trust.

## Alternatives

[rr](https://github.com/rileyhilliard/rr) (Go, rsync) also sends commands to your own machines, is built for coding agents and formats
test results. [Mainframer](https://github.com/Pozzoooo/mainframer) runs a build on one remote machine. rack differs in choosing a machine by its
current load, sending code as git commits, and keeping a job queue with priorities. If you need caching of single build steps, look at Bazel or
Gradle remote caches.

## Development

```sh
python3 test_rack.py         # about 5 minutes; a fake ssh gives each test machine its own home folder
```

`./update-pool.sh` runs the tests and then installs the same version on every machine that has rack. `./link-pool.sh` lets
other machines hand out jobs too.

## Background

rack was made while building [Restlord](https://restlord.com), property management software for small landlords. How it works and why:
[One Python file that sends builds to my idle computers](https://restlord.hashnode.dev/one-python-file-that-sends-builds-to-my-idle-computers).

## License

[MIT](LICENSE)
