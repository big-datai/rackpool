# Security

rack runs your commands on other computers as your user there. It has no accounts, permissions or sandbox of its own.
It relies on SSH for that.

**Only add machines you own and trust.**

- Whoever can use your SSH key can run anything on the other machines.
- A machine that takes jobs sees your code, including uncommitted files that git does not ignore. It keeps a copy in `~/.rack`.
- A machine that takes jobs also sends files back into your working folder. A hacked one could send back harmful files.

What rack does to limit this:

- Git-ignored files stay home unless a job lists them under `send`, or you pass `--send`. A file listed there is stored in that machine's copy of the repo, so don't list signing keys.
- A secret in a file that git does not ignore is sent like any other file.
- From a folder that is no git repo only what you name is sent. Files in it that look like keys or passwords (`.env`, `*.pem`, `*.p8` and so on) are left out by their name; a secret in any other file goes along. These files are deleted on the other machine when the job ends, except those that two jobs in a row used. Videos, photos, sound, PDFs and files that belong to one job (`$NAME` in `send`) always go. When the connection breaks in the middle, what is left goes with a later job of that folder or with `rack clean`, once it is three days old.
- The other machines need no GitHub login. Don't turn on SSH agent forwarding for them.
- `rack ui` listens on 127.0.0.1 only and refuses requests for other host names. It has no login, so other users of the same computer can open it.
- Job logs stay in `~/.rack/jobs`, in folders only your user can open. `rack log` hides the values of `NAME=value` in commands, but `job.json` holds the full command.
- `./link-pool.sh` is optional. It makes SSH keys without a passphrase on the machines you name.

To report a security problem, write to david@restlord.com instead of opening a public issue.

## A dispatcher

A dispatcher (`~/.config/rack/hub`) can log in to every machine that takes jobs. Run it as a user of its own whose home folder is closed to others,
and never run jobs as that user: a job that can read its key reaches all machines. It needs no login on the computers that send jobs, and gets none.
It holds the code of a job, including the files under `send`, until the sender has fetched the result.

## Messages between agents

- Whoever can log in to the dispatcher as its user can write to the agents on every computer that uses it, under any name, and can read all messages. They are plain files there for 30 days.
- The receiving agent is told that another agent wrote the message and that it approves nothing. That is an instruction to a language model, not a lock. What an agent may do is
  decided by the permission rules of Claude Code on that computer. In a chat that skips permission questions nothing else stands between a message and a command.
- `rack install` adds the hook that brings messages. Without `~/.config/rack/hub` there are none.
