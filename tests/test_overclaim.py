"""Second-review fixes: the launch sheet claims no more than the command does.

A  `runs as` resolves through confine_target — the harness's own cwd picks the
   place before the account, and a refused resolution names the configured
   account as `requested`, never os.
B  A word after `--` that reads as a flag caps lane/allow/deny/dirs at
   `requested`; a known bypass still reaches `no limit`, and runs_as is not a
   flag row.
C  pi's allow flag is its permission flag — the lane keeps its class only
   while the value in force is the lane's own.
D  --flag=value counts only where the parser is on record to read it (grok's
   clap, codex's own state); pi, claude and omp take the separate form.
E  On a bypass launch allow and dirs claim no class; deny keeps its own.
F  A bypass is whole words and known flag values, not any word containing
   "bypass".
G  `catalog --check` judges enforce.runs_as against the strongest account the
   harness, a place or [defaults] could supply.
H  `--dry-run` mirrors the launch: the launch-time name, a missing folder
   refuses, a control character in a passthrough word refuses, an unreadable
   or newer-schema roster refuses, and it says what it did not run.
"""
import contextlib
import io
import json
import os
import pwd
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cowbell as hm  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SEED_PATH = REPO_ROOT / "harnesses.toml"
ME = pwd.getpwuid(os.geteuid()).pw_name
OTHER_UID = "cowbell-no-such-account"  # unresolvable: the ask was still a drop
EXISTING_OTHER = next((p.pw_name for p in pwd.getpwall() if p.pw_uid != os.geteuid()), "")


def load_seed() -> dict:
    """The shipped seed, normalised the way load_catalog leaves a row."""
    with open(SEED_PATH, "rb") as fh:
        cat = tomllib.load(fh)
    cat.setdefault("schema", 1)
    cat.setdefault("defaults", {})
    cat.setdefault("lanes", {})
    for h in cat.get("harness", []):
        h.setdefault("kind", h["id"])
        h.setdefault("family", h["kind"])
        h.setdefault("egress", "vendor")
        h.setdefault("trust_tool", h["id"])
        h.setdefault("models", [])
        h.setdefault("resume", [])
    return cat


def spec(hid: str, **kw) -> "hm.LaunchSpec":
    return hm.LaunchSpec(harness=hid, **kw)


def cls(cat, h, key, sp=None, root="/tmp"):
    return hm.limit_enforcement(cat, h, key, sp or spec(h.get("id", "x")), root)


def cmd_text(cmd: list) -> str:
    """The sheet's command lines as one line: `$ word …` with the wrap undone."""
    return " ".join(x.strip() for x in cmd).removeprefix("$ ").strip()


class RunsAsOwnCwd(unittest.TestCase):
    """A — the `runs as` row resolves through confine_target, which applies
    the harness's own cwd before looking up the place."""

    def setUp(self):
        self.cat = load_seed()
        self.place = tempfile.mkdtemp()
        # a harness folder must belong to the caller: a throwaway one, with that check answered
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.home = os.path.realpath(base.name)
        owns = mock.patch.object(hm, "_uid_owns", return_value=True)
        owns.start()
        self.addCleanup(owns.stop)
        self._color = mock.patch.object(hm, "color_on", return_value=False)
        self._color.start()
        self.addCleanup(self._color.stop)

    def test_harness_cwd_redirects_the_place_lookup(self):
        # A claude row with its own cwd, started from a place that names an
        # account and a wall, must not show that account: the launch starts in
        # the harness folder, where nothing supplies a drop.
        cat = {**self.cat, "places": {"lab": {"cwd": self.place, "unix_user": "nobody",
                                              "nono_profile": "/etc/x.json"}}}
        h = {**hm.harness_by_id(cat, "claude"), "cwd": self.home}
        body, _, _, cmd = hm.sheet_body(cat, h, spec("claude", name="p", lane="green"),
                                        self.place, cols=80)
        who = os.environ.get("USER") or "you"
        self.assertIn(f"     runs as        {who}", body)
        self.assertTrue(all("nobody" not in ln for ln in body), body)
        self.assertTrue(all("· os" not in ln for ln in body), body)
        self.assertEqual(cmd_text(cmd), "claude --permission-mode plan")

    def test_refused_resolution_names_the_account_as_requested(self):
        # confine_target exits when the harness's own folder cannot be
        # entered: the row still names the configured account — marked
        # requested, never os — and the command area shows the refusal.
        cat = {**self.cat, "places": {"lab": {"cwd": self.place, "unix_user": "nobody",
                                              "nono_profile": "/etc/x.json"}}}
        gone = os.path.join(tempfile.mkdtemp(), "gone")
        h = {**hm.harness_by_id(cat, "claude"), "cwd": gone}
        body, _, _, cmd = hm.sheet_body(cat, h, spec("claude", name="p", lane="green"),
                                        self.place, cols=80)
        self.assertIn("     runs as        nobody · requested", body)
        self.assertTrue(any("refused" in ln for ln in cmd), cmd)


class ExtraDashWords(unittest.TestCase):
    """B — a passthrough word starting with `-` could re-set a flag, so every
    row it could change is `requested` at most."""

    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()

    def test_dash_word_caps_every_flag_row(self):
        claude = hm.harness_by_id(self.cat, "claude")
        sp = spec("claude", lane="green", allow="Read", deny="Bash", dirs=["/tmp"],
                  extra=["--permission-mode", "acceptEdits"])
        for key in ("lane", "deny"):
            with self.subTest(key=key):
                self.assertEqual(cls(self.cat, claude, key, sp, self.root), "requested")
        omp = hm.harness_by_id(self.cat, "omp")  # an allow flag that does limit
        self.assertEqual(cls(self.cat, omp, "allow", spec("omp", lane="green", allow="read", extra=["--x"]),
                             self.root), "requested")

    def test_runs_as_is_not_a_flag_row(self):
        h = {**hm.harness_by_id(self.cat, "claude"), "unix_user": EXISTING_OTHER,
             "nono_profile": "/x"}
        sp = spec("claude", lane="green", extra=["--verbose"])
        self.assertEqual(cls(self.cat, h, "runs_as", sp, self.root), "os")

    def test_alias_and_second_flag_spellings_cap_too(self):
        # the cases flag-spotting missed: pi -t, a second claude
        # --permission-mode, a second codex --sandbox
        pi = hm.harness_by_id(self.cat, "pi")
        self.assertEqual(cls(self.cat, pi, "lane",
                             spec("pi", lane="green", extra=["-t", "read,bash"]),
                             self.root), "requested")
        claude = hm.harness_by_id(self.cat, "claude")
        self.assertEqual(cls(self.cat, claude, "lane",
                             spec("claude", lane="green",
                                  extra=["--permission-mode", "acceptEdits"]),
                             self.root), "requested")
        codex = hm.harness_by_id(self.cat, "codex")
        self.assertEqual(cls(self.cat, codex, "lane",
                             spec("codex", lane="green",
                                  extra=["--sandbox", "workspace-write"]),
                             self.root), "requested")

    def test_known_bypass_extra_still_no_limit(self):
        claude = hm.harness_by_id(self.cat, "claude")
        self.assertEqual(cls(self.cat, claude, "lane",
                             spec("claude", lane="green",
                                  extra=["--dangerously-skip-permissions"]),
                             self.root), "")

    def test_non_dash_extra_changes_nothing(self):
        claude = hm.harness_by_id(self.cat, "claude")
        self.assertEqual(cls(self.cat, claude, "lane",
                             spec("claude", lane="green", extra=["fix", "the", "tests"]),
                             self.root), "agent")


class LaneOwnValue(unittest.TestCase):
    """C — the lane class is what the lane's own argv earns."""

    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()

    def test_allow_on_the_permission_flag_overwrites_the_lane(self):
        pi = hm.harness_by_id(self.cat, "pi")
        # --allow re-uses --tools: a different value in force is not the lane's
        self.assertEqual(cls(self.cat, pi, "lane",
                             spec("pi", lane="green", allow="read,write"), self.root),
                         "requested")
        # the same value keeps it
        self.assertEqual(cls(self.cat, pi, "lane",
                             spec("pi", lane="green", allow="read"), self.root), "agent")

    def test_allow_on_another_flag_does_not(self):
        omp = hm.harness_by_id(self.cat, "omp")
        # omp's allow flag is --tools; its permission flag is --approval-mode
        self.assertEqual(cls(self.cat, omp, "lane",
                             spec("omp", lane="green", allow="read"), self.root), "agent")


class EqualsForm(unittest.TestCase):
    """D --flag=value counts only where its parsing is on record."""

    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()

    def lane_with(self, hid, argv):
        h = hm.harness_by_id(self.cat, hid)
        self.cat["lanes"][h["kind"]]["green"] = argv
        return cls(self.cat, h, "lane", spec(hid, lane="green"), self.root)

    def test_pi_separate_form_only(self):
        self.assertEqual(self.lane_with("pi", ["--tools=read"]), "requested")
        self.assertEqual(self.lane_with("pi", ["--tools", "read"]), "agent")

    def test_claude_separate_form_only(self):
        self.assertEqual(self.lane_with("claude", ["--permission-mode=plan"]), "requested")
        self.assertEqual(self.lane_with("claude", ["--permission-mode", "plan"]), "agent")

    def test_omp_separate_form_only(self):
        self.assertEqual(self.lane_with("omp", ["--approval-mode=always-ask"]), "requested")
        self.assertEqual(self.lane_with("omp", ["--approval-mode", "always-ask"]), "agent")

    def test_grok_clap_reads_the_equals_form(self):
        self.assertEqual(self.lane_with("grok", ["--permission-mode=plan"]), "agent")
        self.assertEqual(self.lane_with("grok", ["--permission-mode", "plan"]), "agent")


class BypassClasses(unittest.TestCase):
    """E + F — on a bypass launch allow and dirs claim nothing (deny keeps its
    class), and a bypass is whole words and known flag values."""

    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()
        self.claude = hm.harness_by_id(self.cat, "claude")

    def test_bypass_strips_allow_and_dirs_but_not_deny(self):
        sp = spec("claude", lane="red", allow="Read", deny="Bash", dirs=["/tmp"])
        self.assertEqual(cls(self.cat, self.claude, "allow", sp, self.root), "")
        self.assertEqual(cls(self.cat, self.claude, "dirs", sp, self.root), "")
        self.assertEqual(cls(self.cat, self.claude, "deny", sp, self.root), "agent")
        self.assertEqual(cls(self.cat, self.claude, "lane", sp, self.root), "")

    def test_bypass_via_extra_strips_the_same_rows(self):
        sp = spec("claude", lane="green", allow="Read", deny="Bash", dirs=["/tmp"],
                  extra=["--dangerously-skip-permissions"])
        self.assertEqual(cls(self.cat, self.claude, "allow", sp, self.root), "")
        self.assertEqual(cls(self.cat, self.claude, "dirs", sp, self.root), "")
        self.assertEqual(cls(self.cat, self.claude, "deny", sp, self.root), "requested")
        self.assertEqual(cls(self.cat, self.claude, "lane", sp, self.root), "")

    def test_a_word_containing_bypass_is_not_one(self):
        # a prompt word, a flag value's text, and a --add-dir path that merely
        # contain "bypass" are not bypass flags
        self.assertEqual(cls(self.cat, self.claude, "lane",
                             spec("claude", lane="green", extra=["bypass"]), self.root),
                         "agent")
        self.assertEqual(cls(self.cat, self.claude, "lane",
                             spec("claude", lane="green",
                                  extra=["--note", "bypass=x"]),
                             self.root), "requested")  # a dash word, not a bypass
        self.assertEqual(cls(self.cat, self.claude, "lane",
                             spec("claude", lane="green", dirs=["/src/bypass"]),
                             self.root), "agent")
        # whole words and known values still are
        self.assertEqual(cls(self.cat, self.claude, "lane",
                             spec("claude", lane="green",
                                  extra=["--dangerously-skip-permissions"]),
                             self.root), "")
        self.assertEqual(cls(self.cat, self.claude, "lane",
                             spec("claude", lane="green",
                                  extra=["--permission-mode", "bypassPermissions"]),
                             self.root), "")


class CheckRunsAs(unittest.TestCase):
    """G — `catalog --check` judges enforce.runs_as against the strongest
    account a launch could resolve to."""

    def setUp(self):
        self.cat = load_seed()

    def check(self, cat):
        buf = io.StringIO()
        with mock.patch.object(hm, "installed", return_value=False):
            with contextlib.redirect_stdout(buf):
                rc = hm.cmd_catalog_check(cat)
        return rc, buf.getvalue()

    def test_place_account_means_no_false_raise_warning(self):
        cat = {**self.cat,
               "places": {"lab": {"cwd": tempfile.mkdtemp(), "unix_user": EXISTING_OTHER,
                                  "nono_profile": "/x"}},
               "harness": [{"id": "w", "kind": "pi", "enforce": {"runs_as": "os"}}]}
        rc, out = self.check(cat)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("enforce.runs_as", out)

    def test_defaults_account_means_no_false_raise_warning(self):
        cat = {**self.cat,
               "defaults": {**self.cat.get("defaults", {}), "unix_user": EXISTING_OTHER,
                            "nono_profile": "/x"},
               "harness": [{"id": "w", "kind": "pi", "enforce": {"runs_as": "os"}}]}
        rc, out = self.check(cat)
        self.assertEqual(rc, 0, out)
        self.assertNotIn("enforce.runs_as", out)

    def test_no_account_anywhere_still_warns(self):
        cat = {**self.cat,
               "harness": [{"id": "w", "kind": "pi", "enforce": {"runs_as": "os"}}]}
        rc, out = self.check(cat)
        self.assertIn("enforce.runs_as 'os' raises", out)


class DryRunContract(unittest.TestCase):
    """H — the dry run mirrors the launch: its name, its refusals, its report
    of what it did not run."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = mock.patch.dict(os.environ, {
            "COWBELL_CONFIG_DIR": str(self.tmp / "cfg"),
            "COWBELL_STATE_DIR": str(self.tmp / "state"),
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.cat = load_seed()
        self.root = str(self.tmp)
        self.ctx = hm.Ctx(cwd=self.root, mode="here", live=hm.LiveSource())
        self._color = mock.patch.object(hm, "color_on", return_value=False)
        self._color.start()
        self.addCleanup(self._color.stop)

    def _patches(self):
        return (mock.patch.object(hm, "installed", return_value=True),
                mock.patch.object(hm, "seat_file", return_value=None),
                mock.patch.object(hm, "trust_available", return_value=False),
                mock.patch.object(hm, "launch"),
                mock.patch.object(hm, "run_requires"),
                mock.patch.object(hm, "ensure_accepted"))

    def run_dry(self, hid="claude", **kw):
        pi, sf, ta, launch, rr, ea = self._patches()
        buf = io.StringIO()
        with pi, sf, ta, launch as lch, rr, ea, contextlib.redirect_stdout(buf):
            hm.cmd_new(self.ctx, self.cat, hid, dry_run=True, **kw)
        lch.assert_not_called()
        return buf.getvalue()

    def write_roster(self, data):
        state = self.tmp / "state"
        state.mkdir(parents=True, exist_ok=True)
        (state / "roster.json").write_text(json.dumps(data))

    def test_uses_the_name_the_launch_would_use(self):
        self.write_roster({"schema": 1, "harnesses": [{"name": "claude"}]})
        out = self.run_dry(lane="green")
        self.assertIn("claude-2", out)

    def test_refuses_a_missing_root(self):
        pi, sf, ta, launch, rr, ea = self._patches()
        buf = io.StringIO()
        with pi, sf, ta, launch, rr, ea, contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as cm:
                hm.cmd_new(self.ctx, self.cat, "claude", dry_run=True,
                           root="/cowbell-no-such-dir")
        self.assertIn("is not a directory", str(cm.exception))
        self.assertEqual(buf.getvalue(), "")  # refused before the sheet

    def test_refuses_a_control_character_in_a_passthrough_word(self):
        pi, sf, ta, launch, rr, ea = self._patches()
        buf = io.StringIO()
        with pi, sf, ta, launch, rr, ea, contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as cm:
                hm.cmd_new(self.ctx, self.cat, "claude", dry_run=True, lane="green",
                           extra=["a\nb"])
        self.assertIn("control character", str(cm.exception))
        self.assertIn("'a\\nb'", str(cm.exception))  # repr'd: no raw control char

    def test_refuses_an_unreadable_roster(self):
        state = self.tmp / "state"
        state.mkdir(parents=True, exist_ok=True)
        (state / "roster.json").write_bytes(b"not json")
        pi, sf, ta, launch, rr, ea = self._patches()
        buf = io.StringIO()
        with pi, sf, ta, launch, rr, ea, contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as cm:
                hm.cmd_new(self.ctx, self.cat, "claude", dry_run=True)
        self.assertIn("roster.json", str(cm.exception))
        self.assertEqual(buf.getvalue(), "")

    def test_refuses_a_newer_schema_roster(self):
        self.write_roster({"schema": 2, "harnesses": []})
        pi, sf, ta, launch, rr, ea = self._patches()
        buf = io.StringIO()
        with pi, sf, ta, launch, rr, ea, contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as cm:
                hm.cmd_new(self.ctx, self.cat, "claude", dry_run=True)
        self.assertIn("schema 2", str(cm.exception))

    def test_names_what_it_did_not_run(self):
        h = {"id": "w", "kind": "pi", "trust_tool": "w", "models": [],
             "requires": [["true"]], "check": ["true"]}
        cat = {**self.cat, "harness": self.cat["harness"] + [h]}
        pi, sf, ta, launch, rr, ea = self._patches()
        buf = io.StringIO()
        with pi, sf, ta, launch, rr, ea, contextlib.redirect_stdout(buf):
            hm.cmd_new(self.ctx, cat, "w", dry_run=True, lane="green")
        self.assertIn("not run in a dry run: requires, check", buf.getvalue())
        # only the fields the row carries are named
        h2 = {"id": "w2", "kind": "pi", "trust_tool": "w2", "models": [], "requires": [["true"]]}
        cat2 = {**self.cat, "harness": self.cat["harness"] + [h2]}
        buf = io.StringIO()
        with pi, sf, ta, launch, rr, ea, contextlib.redirect_stdout(buf):
            hm.cmd_new(self.ctx, cat2, "w2", dry_run=True, lane="green")
        self.assertIn("not run in a dry run: requires\n", buf.getvalue())
        self.assertNotIn("check", buf.getvalue().splitlines()[-1])
        # a row with neither prints no such line
        self.assertNotIn("not run in a dry run", self.run_dry(lane="green"))

    def test_the_whole_command(self):
        # model, effort, dirs and the passthrough all reach the command the
        # sheet shows — the one the launch would run
        d = os.path.realpath(tempfile.mkdtemp())
        out = self.run_dry(model="claude-opus-5", effort="high", lane="green",
                           dirs=[d], extra=["--verbose", "notes"])
        # the wrap may split the command over lines; join it back
        idx = out.splitlines().index(next(x for x in out.splitlines() if x.strip().startswith("$")))
        cmd = " ".join(x.strip() for x in out.splitlines()[idx:] if not x.strip().startswith("!"))
        cmd = cmd.removeprefix("$ ").strip()
        self.assertEqual(
            cmd,
            f"claude --session-id <new id> --model claude-opus-5 --effort high "
            f"--permission-mode plan --add-dir {d} --verbose notes --name claude")
        # and the lane row still shows what the dash-word passthrough did to it
        self.assertIn("permissions    green · requested", out)

    def test_defaults_unix_user_on_the_runs_as_row(self):
        cat = {**self.cat,
               "defaults": {**self.cat.get("defaults", {}), "unix_user": EXISTING_OTHER,
                            "nono_profile": "/x"}}
        h = hm.harness_by_id(cat, "claude")
        body, _, _, _ = hm.sheet_body(cat, h, spec("claude", name="p", lane="green"),
                                      self.root, cols=80)
        self.assertIn(f"     runs as        {EXISTING_OTHER} · os", body)


class JoinedReview(unittest.TestCase):
    """Over-claims the review of the joined branch found."""

    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()
        self.addCleanup(os.rmdir, self.root)

    def test_a_plain_word_can_widen_a_list_flag(self):
        h = hm.harness_by_id(self.cat, "claude")
        sp = spec("claude", lane="green", allow="Read", deny="Bash", dirs=["/tmp"], extra=["/"])
        got = {k: hm.limit_enforcement(self.cat, h, k, sp, self.root) for k in ("lane", "allow", "deny", "dirs")}
        self.assertEqual(got, {"lane": "agent", "allow": "", "deny": "requested", "dirs": ""})

    def test_dirs_claim_nothing_on_a_codex_lane_with_no_sandbox(self):
        for words in (["-sdanger-full-access"], ["-c", 'sandbox_mode="danger-full-access"'],
                      ["-c", "default_permissions=:danger-full-access"]):
            cat = {**self.cat, "lanes": {**self.cat["lanes"],
                                         "codex": {**self.cat["lanes"]["codex"], "yellow": words}}}
            with self.subTest(words=words):
                sp = spec("codex", lane="yellow", dirs=["/tmp"])
                self.assertEqual(hm.limit_enforcement(cat, hm.harness_by_id(cat, "codex"), "dirs", sp, self.root), "")

    def test_an_account_drop_with_no_wall_is_not_os(self):
        h = {**hm.harness_by_id(self.cat, "claude"), "unix_user": "nobody"}
        sp = spec("claude")
        self.assertEqual(hm.limit_enforcement(self.cat, h, "runs_as", sp, self.root), "requested")
        h["nono_profile"] = "/p.json"
        self.assertEqual(hm.limit_enforcement(self.cat, h, "runs_as", sp, self.root), "os")

    def test_a_dry_run_refuses_a_bad_boundary_file_like_the_launch(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"COWBELL_STATE_DIR": d}):
            hm.boundaries_path().write_text("[]")
            with self.assertRaisesRegex(SystemExit, "not a session boundary file"):
                hm.cmd_new(hm.Ctx(cwd=self.root, live=hm.LiveSource()), self.cat, "claude",
                           root=self.root, dry_run=True)


class GrilledRows(unittest.TestCase):
    """Rows that read as limits and were not."""

    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()
        self.addCleanup(os.rmdir, self.root)

    def sheet(self, hid, cat=None, **kw):
        cat = cat or self.cat
        body, _, _, cmd = hm.sheet_body(cat, hm.harness_by_id(cat, hid), spec(hid, name="n", **kw), self.root, cols=80)
        return [hm.ANSI_RE.sub("", x) for x in body], "\n".join(hm.ANSI_RE.sub("", x) for x in cmd)

    def row(self, body, label):
        return next(x for x in body if x.startswith("     " + label))

    def test_a_pre_approval_is_not_shown_as_a_tool_limit(self):
        for hid in ("claude", "grok"):
            body, _ = self.sheet(hid, lane="yellow", allow="Read")
            self.assertEqual(self.row(body, "pre-approved").split(), ["pre-approved", "Read"])
            self.assertFalse([x for x in body if "tools allow" in x])
            self.assertIn("none", self.row(self.sheet(hid, lane="yellow")[0], "pre-approved"))
        body, _ = self.sheet("omp", lane="yellow", allow="read")
        self.assertTrue(self.row(body, "tools allow").endswith("read · agent"))

    def test_an_extra_folder_carries_no_protection_word(self):
        for hid in ("claude", "codex"):
            self.assertEqual(self.row(self.sheet(hid, lane="yellow", dirs=["/tmp"])[0], "also in").split()[-1], "/tmp")

    def test_codex_says_its_sandbox_has_exceptions_and_names_them(self):
        words = "approvals or codex rules can lift the sandbox"
        for lane in ("green", "yellow"):
            body, cmd = self.sheet("codex", lane=lane)
            self.assertTrue(self.row(body, "permissions").endswith("os, with exceptions"))
            self.assertIn(words, cmd)
        self.assertNotIn(words, self.sheet("codex", lane="red")[1])

    def test_the_launch_preview_does_not_call_a_pre_approval_a_limit(self):
        for hid, label in (("claude", "pre-approved:"), ("grok", "pre-approved:"), ("omp", "tools allow:")):
            out = io.StringIO()
            with mock.patch.object(hm, "unix_confine", side_effect=lambda cat, root, cmd, h=None: cmd), \
                    mock.patch.object(hm, "ask", return_value=""), \
                    contextlib.redirect_stdout(out):
                hm.preview_harness_launch(self.cat, {**hm.harness_by_id(self.cat, hid), "tools_allow": "Read"}, self.root)
            text = hm.ANSI_RE.sub("", out.getvalue())
            self.assertIn(label, text)
            self.assertEqual("tools allow:" in text, hid == "omp")

    def test_codex_read_only_says_it_drops_the_extra_folder(self):
        words = "codex ignores extra folders in read-only"
        self.assertIn(words, self.sheet("codex", lane="green", dirs=["/tmp"])[1])
        self.assertNotIn(words, self.sheet("codex", lane="yellow", dirs=["/tmp"])[1])
        self.assertNotIn(words, self.sheet("codex", lane="green")[1])
        codex = hm.harness_by_id(self.cat, "codex")
        for argv in (["-s", "read-only"], ["-sread-only"], ["--sandbox=read-only"], ["-c", "sandbox_mode=read-only"],
                     ["-c", 'sandbox_mode="read-only"']):
            with self.subTest(argv=argv):
                self.assertIn(words, hm.codex_notes(codex, ["codex"] + argv, True, False))
        self.assertNotIn(words, hm.codex_notes(codex, ["codex", "-s", "workspace-write", "--add-dir", "/x/read-only"],
                                               True, False))

    def test_an_unknown_allow_flag_is_only_requested(self):
        h = {**hm.harness_by_id(self.cat, "claude"), "tools_allow_flag": "--allow-tool"}
        sp = spec("claude", lane="yellow", allow="Read")
        self.assertEqual(hm.limit_enforcement(self.cat, h, "allow", sp, self.root), "requested")
        self.assertEqual(hm.limit_enforcement(self.cat, {**h, "tools_allow_flag": "--tools"}, "allow", sp, self.root),
                         "agent")

    def test_a_walled_codex_says_its_own_sandbox_may_fail(self):
        words = "own sandbox may fail inside this wall"
        rows = [{**h, "nono_profile": "/p.json", "unix_user": "nobody"} if h["id"] == "codex" else h
                for h in self.cat["harness"]]
        with mock.patch.object(hm, "unix_confine", side_effect=lambda cat, root, cmd, h=None: cmd):
            self.assertIn(words, self.sheet("codex", {**self.cat, "harness": rows}, lane="yellow")[1])
            self.assertNotIn(words, self.sheet("codex", {**self.cat, "harness": rows}, lane="red")[1])
            self.assertNotIn(words, self.sheet("codex", lane="yellow")[1])


class UnknownBypassFlag(unittest.TestCase):
    def test_a_flag_that_spells_bypass_is_one_even_when_unlisted(self):
        self.assertTrue(hm._argv_is_bypass(["--bypass-everything"]))
        self.assertTrue(hm._argv_is_bypass(["--bypass-everything=1"]))
        self.assertFalse(hm._argv_is_bypass(["--add-dir=/src/bypass", "/src/bypass", "bypass the cache"]))


if __name__ == "__main__":
    unittest.main()
