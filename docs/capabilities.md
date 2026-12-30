# What cowbell passes each seed harness

One row per `[[harness]]` row in the seed catalog (`harnesses.toml`). Every
cell is derived from that file, and `tests/test_capabilities_doc.py`
re-derives the same cells and fails when the two disagree — the table cannot
drift from the seed silently.

This table describes **what cowbell passes on the command line**, not
everything the agent can do. A flag absent here means cowbell does not pass
it; the agent's own defaults and capabilities still apply. See each agent's
own documentation for what its flags mean. The last column's classes were
read from the flags cowbell passes and each vendor's documentation — they
were not measured by running each agent.

| Harness | Resume | Model | Effort | Tools allow | Tools deny | Other directories | Lanes g·y·r | Seat file | Preset class g·y·r |
|---|---|---|---|---|---|---|---|---|---|
| `claude` · Claude Code | `--resume` · `--session-id` | `--model` · 4 models | `--effort` · 5 levels | `--allowedTools` | `--disallowedTools` | `--add-dir` | yes yes yes | `--append-system-prompt-file` | agent agent no-limit |
| `codex` · Codex | `resume` | `--model` · 0 models | `-c model_reasoning_effort={}` · typed | — | — | `--add-dir` | yes yes yes | — | os os no-limit |
| `grok` · Grok CLI | `--resume` | `-m` · 4 models | `--reasoning-effort` · typed | `--allowedTools` | `--disallowed-tools` | `--add-dir` | yes yes yes | — | agent agent no-limit |
| `gemini` · Gemini CLI | — | — | — | — | — | — | no no no | — | — — — |
| `agy` · Antigravity (Gemini) | `--conversation` | — | `--effort` · 5 levels | — | — | `--add-dir` | no no no | — | — — — |
| `opencode` · OpenCode | `--session` | — | — | — | — | — | no no no | — | — — — |
| `pi` · pi | `--session` · `--session-id` | `--model` · 0 models | `--thinking` · 7 levels | `--tools` | — | — | yes yes empty | — | agent agent no-limit |
| `omp` · oh-my-pi | `--resume` | `--model` · 0 models | `--thinking` · 8 levels | `--tools` | — | `--add-dir` | yes yes yes | `--append-system-prompt` | agent agent no-limit |
| `devin` · Devin | — | — | — | — | — | — | no no no | — | — — — |
| `droid` · Droid | — | — | — | — | — | — | no no no | — | — — — |

## Reading the cells

- **Harness** — the `id` cowbell knows the row by, then its `title`.
- **Resume** — the `resume` argv used to replay a session (`codex` uses a
  subcommand: `codex resume <id>`). A second token, when present, is the
  `session_id_flag`: cowbell chooses the session id on a new launch with it,
  which is what makes a harness resumable outside herdr (`—` otherwise).
- **Model** — the `model_flag` a chosen model is passed with, and how many
  models the seed lists for the launch sheet (`0 models`: no list — type one).
- **Effort** — the `effort_flag` a chosen level is passed with (`{}` is where
  the level goes), then how many `efforts` levels the sheet offers, or `typed`
  when the field takes free text.
- **Tools allow / deny** — `tools_allow_flag` / `tools_deny_flag`: the flag
  extra allowed or denied tools are passed with.
- **Other directories** — `add_dir_flag`, passed once per extra directory the
  agent may also work in.
- **Lanes g·y·r** — the green / yellow / red permission presets, in that
  order: `yes` when the kind's `[lanes.<kind>]` table defines argv for that
  lane, `empty` when the lane is defined but appends no argv (pi's red), `no`
  when the kind has no preset for that lane at all.
- **Seat file** — `system_prompt_flag`: the flag a seat file is passed with
  when one is found walking up from the launch directory (`seat_file`,
  default `SEAT.md`).
- **Preset class g·y·r** — the class cowbell can claim for each of the
  green / yellow / red presets, in that order: `os`, `agent`, `requested`,
  `no-limit` for a bypass lane, or `—` when the kind has no preset for that
  lane and nothing is passed. The classes are defined below.

## The three classes

The last column uses the same three class words the launch sheet shows for a
lane choice:

- **os** — the kernel holds it. A drop to another unix account
  (`unix_user`) behind a nono wall (`nono_profile`) is os for **any**
  harness, whatever lane it runs — the kernel and the sandbox, not the
  agent, hold the line, and even a bypass lane stays inside it. So is
  Codex's own sandbox: `--sandbox read-only` and `--sandbox workspace-write`
  make Codex apply an operating-system sandbox to the commands it runs, and
  passing `--sandbox` makes Codex ignore its permission profiles.
- **agent** — the agent's own code honours it, inside the agent's own
  process: permission modes (`--permission-mode acceptEdits`), tool sets
  (`pi --tools`), approval tiers (`omp --approval-mode write`). cowbell
  passes the flag; only the agent's permission system stands behind it.
- **requested** — cowbell cannot show that anything holds it: a `command`
  wrapper script that may ignore the appended flag; `wall = "door"`
  on a harness, because the command raises its own wall and cowbell does
  not verify it — a door is not os.
- **no-limit** — a bypass lane, or a lane that asks the agent for nothing
  (pi's `red = []`), is no limit at all and gets none of the three words: `--permission-mode bypassPermissions`, `--always-approve`,
  `--approval-mode yolo`, `--dangerously-bypass-approvals-and-sandbox`,
  `--sandbox danger-full-access`.
- **—** — the kind has no preset for that lane (no `[lanes.<kind>]` table,
  or the lane is not in it): nothing is passed and the agent keeps its own
  defaults. This says nothing about what the agent can do — only that
  cowbell passed no preset.

No seed row carries `unix_user`, `nono_profile`, `wall`, or `command`, so
every cell above is decided by the lane argv alone. Add them to your own
catalog copy and the class moves: a door or a wrapper to `requested`, an
account behind a nono wall to `os` for every lane.
