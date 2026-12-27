# rack.json

`rack.json` lives in the root of your repo and lists jobs by name. `rack routes` prints them.

| Setting | Meaning | Default |
|---|---|---|
| `run` | the shell command. Required | |
| `on` | names from `~/.config/rack/hosts` that may take the job; it never runs anywhere else | required unless `here` |
| `here` | `true` runs it on your computer, still as a job with an id and a log | `false` |
| `about` | one line for `rack routes` | |
| `dir` | folder to run in, from the repo root | the root |
| `params` | names you may set: `rack submit ios-test DEVICE="iPhone 17"` | none |
| `deps` | folders with a `package-lock.json` to install first. `[]` installs nothing | those with `node_modules` here |
| `send` | git-ignored files the job needs, from the repo root | none |
| `out` | git-ignored files or folders to bring back, from the repo root | none |
| `priority` | `low`, `normal` or `high` | `normal` |
| `busy` | percent CPU or memory above which the machine is too busy | 90 |
| `mem` | GB of memory per job, which sets how many job slots a machine has | 5 |
| `disk` | GB of free disk the machine must have | 10 |
| `wait` | seconds to wait for a machine before giving up with exit code 75 | 7200 |
| `max` | minutes after which the job is flagged as slow | 3 times its usual time |
| `quiet` | minutes without output after which it is flagged as stuck | 15 |

A named job brings back only the `out` paths. Changes it makes to tracked files stay on the other machine.
`rack auto` brings changed files back.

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
