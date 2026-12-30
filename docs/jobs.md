# rack.json

`rack.json` lives in the root of your repo and lists jobs by name. `rack routes` prints them.

| Setting | Meaning | Default |
|---|---|---|
| `run` | the shell command. Required | |
| `on` | names from `~/.config/rack/hosts` that may take the job; it never runs anywhere else | required unless `here` |
| `here` | may it run on your own computer? `true`: only there. `"first"`: there while CPU and memory are below 70%, otherwise on a machine from `on`. `"last"`: on a machine from `on`, and on your computer only when none of them can take it now | `false` |
| `alone` | `true`: never at the same time as another such job on the same machine, whoever sent it | `true` on your own computer, `false` elsewhere |
| `about` | one line for `rack routes` | |
| `dir` | folder to run in, from the repo root | the root |
| `params` | names you may set: `rack submit ios-test DEVICE="iPhone 17"` | none |
| `deps` | folders with a `package-lock.json` to install first. `[]` installs nothing | those with `node_modules` here, and `dir` |
| `send` | files and folders the job needs and git doesn't have: ignored ones, or a file from anywhere on your computer. In a folder that is no git repo: everything the job needs. `$NAME` is the value of a param | none |
| `out` | git-ignored files or folders to bring back, from the repo root. `$NAME` works here too | none |
| `rerun` | `true`: safe to run twice. When the machine goes off in the middle, the job starts again, on another one if it can, twice at most | `false` |
| `priority` | `low`, `normal` or `high` | `normal` |
| `busy` | percent CPU or memory above which the machine is too busy | 90 |
| `mem` | GB of memory per job, which sets how many job slots a machine has | 5 |
| `disk` | GB of free disk the machine must have | 10 |
| `wait` | seconds to wait for a machine before giving up with exit code 75 | 7200 |
| `max` | minutes after which the job is flagged as slow | 3 times its usual time |
| `quiet` | minutes without output after which it is flagged as stuck | 15 |

Jobs on your own computer stand in the same line as jobs that others send to it. Two builds there wait for each other without a lock of your own.
They run in your folder as it is at that moment, not in a copy. Set `"alone": false` for a small job that may run beside a build.
A big build that other machines can do too: `"on": ["linux"], "here": "last"`. A quick check: `"here": "first"`.
Machines in `~/.config/rack/first` go before all of this: a job that has one of them in `on` waits up to 10 minutes for them, also with `"here": "first"`, before your computer or another machine from `on` gets it. With a dispatcher, its file decides.

A named job brings back only the `out` paths. After a job that passed, all files there come back, also those the build tool found up to date and didn't write again. Changes it makes to tracked files stay on the other machine.
`rack auto` brings changed files back.

A script may keep a cache, such as Xcode's derived data, in `~/.rack/dd/<name>`. It stays between jobs, and rack deletes it only when the disk is too full for the next job.

Job slots per machine: the smaller of memory divided by `mem` and threads divided by 4, and at least 1.

## Files that are not in git: videos, photos, data

Put a `rack.json` into the folder, also when it is no git repo. Then only what `send` names travels, and only what `out` names comes back:

```json
{"jobs": {"video": {
  "about": "Make one finished video",
  "on": ["linux", "mini", "air"],
  "params": ["KEY", "SRC"],
  "send": ["*.sh", "fonts", "$SRC"],
  "out": ["out/$KEY"],
  "run": "bash make.sh \"$KEY\" \"$SRC\"",
  "rerun": true
}}}
```

`rack submit video KEY=intro SRC="/Users/me/Uploads/IMG_0042.MOV"` sends the scripts, the fonts and that one video. One job per video: thirty jobs then spread over all machines, and each machine takes the next one when it has room.
Without a job file: `rack auto --send make.sh --send ~/Uploads/IMG_0042.MOV --out out -- 'bash make.sh intro ~/Uploads/IMG_0042.MOV'`.

```mermaid
flowchart LR
  V[Video, anywhere on your computer] --> P[One package per job<br>~/.rack/repos/sent]
  S[Scripts and files that `send` names] --> P
  P -->|SSH, only what is new there| W[Free machine<br>the job runs in its own folder]
  W -->|`out`| C{Changed here<br>meanwhile?}
  C -->|no| O[Your folder]
  C -->|yes| R[rack-results-ID<br>yours stays as it is]
  W -.->|job over| D[Video, results and folder<br>are deleted there]
```

- **Paths.** Full paths of the folder and of sent files in the command are changed to those on the other machine. Inside a script use relative paths or `$RACK_TOP`, the job's folder on whatever machine it runs. rack does not look into scripts.
- **Programs** such as ffmpeg must be on the other machine. If a command is not found there, `rack auto` tries the next machine; a named job fails.
- **Nothing is overwritten that is newer.** A file that changed on your computer after the job was sent stays, and the job's version goes into `rack-results-<id>` beside it. The exit code is then 74.
- **Nothing stays.** When the job ends, its files are deleted on the other machine and on the dispatcher. Files that two jobs in a row sent, such as scripts and fonts, stay there so that they travel once. Videos, photos, sound and PDFs never stay, nor does anything that `send` names with a `$NAME`.
- **Passwords and keys** (`.env`, `*.pem`, `*.key`, `*.p8`, `id_rsa` and the like) inside a folder that you send are left out, and rack says so. A file that you name itself is always sent.
- **A folder inside a git repo** that should work like this gets `"git": false` at the top of its own `rack.json`, or `--folder .` with `rack auto`.
- Empty folders don't travel. Those named in `out` are made on the other machine.

## Exit codes

| Code | Meaning |
|---|---|
| the job's own | from `rack wait`, `rack run` and `rack auto` |
| 75 | no machine took the job; nothing was run |
| 74 | the job passed, but its files could not be copied back cleanly |
| 99 | from `rack wait`: still going |
| 130 | cancelled |
| 255 | the connection was lost in the middle; it is not started again by itself, except with `rerun` |
