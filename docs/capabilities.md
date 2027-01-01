# What cowbell passes each seed harness

One row per `[[harness]]` row in the seed catalog (`harnesses.toml`). Every
column except the last is derived from that file, and
`tests/test_capabilities_doc.py` re-derives those cells and fails when the
two disagree — they cannot drift from the seed silently. The last column is
a reviewed judgement pinned by the test: a maintainer classed each seeded
lane's argv once, and the test fails on any lane argv its map does not know
until someone judges it too.

This table describes **what cowbell passes on the command line**, not
everything the agent can do. A flag absent here means cowbell does not pass
it; the agent's own defaults and capabilities still apply. The class
judgements rest on the flags cowbell passes and each vendor's documentation
(linked below) — they were not measured by running each agent. The exception is
Codex's yellow lane: one fresh launch on macOS (codex-cli 0.173.0-alpha.4.1)
wrote inside its folder and was refused a write to the folder beside it. The
other Codex lanes, a resumed Codex and Codex behind a wall have not been run.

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
  extra allowed or denied tools are passed with. `--tools` leaves the agent
  only the tools it names; `--allowedTools` only stops it asking for them.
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
  `no-limit` for a lane that asks the agent for nothing, or `—` when the
  kind has no preset for that lane and nothing is passed. The classes are
  defined below.

## The classes

- **os** — the kernel holds it. A drop to another unix account
  (`unix_user`) behind a nono wall (`nono_profile`) is os for **any**
  harness, whatever lane it runs — the kernel and the sandbox, not the
  agent, hold the line, and even a bypass lane stays inside it. So is
  Codex's own sandbox: `--sandbox read-only` and `--sandbox workspace-write`
  make Codex apply an operating-system sandbox to the commands it runs —
  the class covers those commands, and the sheet writes it as
  `os, with exceptions`. Three caveats, the first and last OpenAI-documented: an
  approved request can run outside the sandbox (with `on-request` approval,
  Codex asks when a command needs to go beyond the boundary and an approval
  lets it); a command that an allow rule in a Codex `*.rules` file matches
  runs outside it with no prompt, whether the rule is yours or comes with a
  project Codex trusts (read from Codex 0.160.1 source,
  `core/src/exec_policy.rs`); and passing `--sandbox` makes Codex ignore its permission
  profiles — except managed `allowed_permission_profiles`, which makes
  Codex use permission profiles even then. Inside a nono wall Codex's own
  sandbox may fail to start; the sheet says so.
- **agent** — the agent's own code honours it, inside the agent's own
  process: permission modes (`--permission-mode acceptEdits`), tool sets
  (`pi --tools`), approval tiers (`omp --approval-mode write`). cowbell
  passes the flag; only the agent's permission system stands behind it. A
  deny flag, and an allow flag that removes every other tool (`--tools`),
  are `agent` too.
- **requested** — cowbell cannot show that anything holds it, on a lane
  that asks the agent for something: a `command` wrapper script that may
  ignore the appended flag; `wall = "door"` on a harness, because the
  command raises its own wall and cowbell does not verify it — a door is
  not os. On a bypass or empty lane a door or a wrapper changes nothing:
  the lane asked for no limit, and `no-limit` is what it stays.
- **no class** — a row that grants something limits nothing, so it carries
  none of these words. `--add-dir` gives the agent another folder (Codex
  ignores it in `read-only`, and the sheet says so). `--allowedTools`, on
  Claude Code and Grok, lets the named tools run without asking and leaves
  every other tool in place, so the sheet calls that row `pre-approved`.
- **no-limit** — a bypass lane, or a lane that asks the agent for nothing
  (pi's `red = []`), is no limit at all and gets none of the three words:
  `--permission-mode bypassPermissions`, `--always-approve`,
  `--approval-mode yolo`, `--dangerously-bypass-approvals-and-sandbox`,
  `--sandbox danger-full-access`. An account behind a nono wall is the
  exception on the `runs as` row, not this one: the kernel holds the
  session whatever the lane asked, so `runs as` reads `os` while the lane
  itself still shows `no-limit`.
- **—** — the kind has no preset for that lane (no `[lanes.<kind>]` table,
  or the lane is not in it): nothing is passed and the agent keeps its own
  defaults. This says nothing about what the agent can do — only that
  cowbell passed no preset.

No seed row carries `unix_user`, `nono_profile`, `wall`, or `command`, so
every class cell above is decided by the lane argv alone. Add them to your
own catalog copy and the sheet moves: an account behind a nono wall makes
the `runs as` row `os` whatever the lane — every lane keeps its own class,
a bypass lane included; a door or a wrapper takes the lane to `requested`
on a lane that asks the agent for something — on a bypass or empty lane
they change nothing and the class stays `no-limit`.

## Where the flags are documented

One vendor source per lane-bearing kind; the class judgement for each lane
was read from the flag's entry there.

- `claude` — `--permission-mode` (`plan`, `acceptEdits`,
  `bypassPermissions`), `--allowedTools` and `--disallowedTools`:
  [Claude Code CLI reference](https://code.claude.com/docs/en/cli-reference).
- `codex` — `--sandbox` (`read-only`, `workspace-write`,
  `danger-full-access`) and `--dangerously-bypass-approvals-and-sandbox`:
  [Codex command line options](https://learn.chatgpt.com/docs/developer-commands?surface=cli);
  how the sandbox and approvals behave: [Sandboxing](https://learn.chatgpt.com/docs/sandboxing);
  permission profiles and the managed `allowed_permission_profiles`
  exception: [Permissions](https://learn.chatgpt.com/docs/permissions).
- `grok` — `--permission-mode` (`plan`, `acceptEdits`, …) and
  `--always-approve`: [grok-build shell README](https://github.com/xai-org/grok-build/blob/main/crates/codegen/xai-grok-shell/README.md);
  `--allowedTools` as an alias of Claude Code's flag:
  [Grok CLI reference](https://docs.x.ai/build/cli/reference).
- `pi` — `--tools`: [pi command line](https://github.com/badlogic/pi-mono/blob/main/packages/coding-agent/docs/cli.md).
- `omp` — `--approval-mode` (`always-ask`, `write`, `yolo`): [oh-my-pi CLI
  reference](https://github.com/can1357/oh-my-pi/blob/main/docs/cli-reference.md).
