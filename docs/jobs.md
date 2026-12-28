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
| `send` | git-ignored files the job needs, from the repo root | none |
| `out` | git-ignored files or folders to bring back, from the repo root | none |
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

## Exit codes

| Code | Meaning |
|---|---|
| the job's own | from `rack wait`, `rack run` and `rack auto` |
| 75 | no machine took the job; nothing was run |
| 74 | the job passed, but its files could not be copied back cleanly |
| 99 | from `rack wait`: still going |
| 130 | cancelled |
| 255 | the connection was lost in the middle; it is not started again by itself |
