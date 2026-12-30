"""limit_enforcement classes, sheet tags, `enforce` overrides and `new --dry-run`."""
import contextlib
import io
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


class LaneClasses(unittest.TestCase):
    """Every seed kind over every lane."""

    EXPECTED = {
        "claude": ("agent", "agent", ""),
        "codex": ("os", "os", ""),
        "grok": ("agent", "agent", ""),
        "pi": ("agent", "agent", ""),
        "omp": ("agent", "agent", ""),
        "gemini": ("requested", "requested", ""),
        "agy": ("requested", "requested", ""),
        "opencode": ("requested", "requested", ""),
        "devin": ("requested", "requested", ""),
        "droid": ("requested", "requested", ""),
    }

    @classmethod
    def setUpClass(cls_):
        cls_.cat = load_seed()
        cls_.root = tempfile.mkdtemp()

    def test_every_seed_kind_and_lane(self):
        for h in self.cat["harness"]:
            for lane, want in zip(("green", "yellow", "red"), self.EXPECTED[h["id"]]):
                with self.subTest(harness=h["id"], lane=lane):
                    got = hm.limit_enforcement(self.cat, h, "lane", spec(h["id"], lane=lane), self.root)
                    self.assertEqual(got, want)

    def test_empty_lane_is_no_limit(self):
        h = hm.harness_by_id(self.cat, "claude")
        self.assertEqual(cls(self.cat, h, "lane", spec("claude")), "")

    def test_codex_decides_from_argv_not_lane_name(self):
        cat = load_seed()
        h = hm.harness_by_id(cat, "codex")
        lanes = cat["lanes"]["codex"]
        lanes["green"] = ["--dangerously-bypass-approvals-and-sandbox"]
        self.assertEqual(cls(cat, h, "lane", spec("codex", lane="green"), self.root), "")
        lanes["red"] = ["--sandbox", "read-only"]
        self.assertEqual(cls(cat, h, "lane", spec("codex", lane="red"), self.root), "os")
        lanes["green"] = ["--sandbox", "danger-full-access"]
        self.assertEqual(cls(cat, h, "lane", spec("codex", lane="green"), self.root), "")
        lanes["green"] = ["--sandbox=workspace-write"]
        self.assertEqual(cls(cat, h, "lane", spec("codex", lane="green"), self.root), "os")
        # No sandbox flag in the final argv: codex's own defaults are not
        # cowbell's to claim — approval policy alone is merely requested.
        lanes["green"] = ["--ask-for-approval", "never"]
        self.assertEqual(cls(cat, h, "lane", spec("codex", lane="green"), self.root), "requested")
        lanes["green"] = ["--sandbox", "bogus"]
        self.assertEqual(cls(cat, h, "lane", spec("codex", lane="green"), self.root), "requested")
        lanes["green"] = ["--verbose"]
        self.assertEqual(cls(cat, h, "lane", spec("codex", lane="green"), self.root), "requested")
        # The --sandbox flag outranks -c sandbox_mode wherever they sit (codex-rs
        # sandbox_mode_override); with no flag, -c decides and a bogus mode claims nothing.
        for argv, want in ((["--sandbox", "read-only", "-c", "sandbox_mode=bogus"], "os"),
                           (["-c", "sandbox_mode=bogus", "--sandbox", "read-only"], "os"),
                           (["-c", "sandbox_mode=bogus"], "requested"),
                           (["-c", "sandbox_mode=workspace-write"], "os")):
            lanes["green"] = argv
            with self.subTest(argv=argv):
                self.assertEqual(cls(cat, h, "lane", spec("codex", lane="green"), self.root), want)
        # the same words as a passthrough only reach "requested": an extra flag
        # can re-set anything, so the sheet vouches for nothing it could change
        lanes["green"] = ["--sandbox", "read-only"]
        self.assertEqual(cls(cat, h, "lane",
                             spec("codex", lane="green", extra=["-c", "sandbox_mode=bogus"]),
                             self.root), "requested")
        lanes["green"] = []
        self.assertEqual(cls(cat, h, "lane",
                             spec("codex", lane="green", extra=["-c", "sandbox_mode=workspace-write"]),
                             self.root), "requested")

    def test_hand_edited_argv_falls_weaker_never_os(self):
        cat = load_seed()
        # A claude lane edited to argv carrying no permission flag is merely
        # requested — cowbell cannot vouch for it, and never calls it os.
        h = hm.harness_by_id(cat, "claude")
        cat["lanes"]["claude"]["green"] = ["--sandbox", "read-only"]
        self.assertEqual(cls(cat, h, "lane", spec("claude", lane="green"), self.root), "requested")
        # An unknown kind with flags is at most requested.
        cat["lanes"]["zork"] = {"green": ["--wall", "hard"]}
        z = {"id": "zork", "kind": "zork"}
        self.assertEqual(cls(cat, z, "lane", spec("zork", lane="green"), self.root), "requested")

    def test_allow_deny_dirs(self):
        h = hm.harness_by_id(self.cat, "claude")
        # --allowedTools skips prompts for Read and leaves every other tool: no limit
        for hid in ("claude", "grok"):
            self.assertEqual(cls(self.cat, hm.harness_by_id(self.cat, hid), "allow", spec(hid, allow="Read")), "")
        omp = hm.harness_by_id(self.cat, "omp")
        self.assertEqual(cls(self.cat, omp, "allow", spec("omp", allow="read")), "agent")
        self.assertEqual(cls(self.cat, h, "deny", spec("claude", deny="Bash")), "agent")
        self.assertEqual(cls(self.cat, h, "allow", spec("claude")), "")
        no_flag = dict(h); no_flag.pop("tools_allow_flag", None)
        self.assertEqual(cls(self.cat, no_flag, "allow", spec("claude", allow="Read")), "requested")
        for hid in ("claude", "codex", "grok", "omp", "agy"):  # --add-dir grants; it limits nothing
            self.assertEqual(cls(self.cat, hm.harness_by_id(self.cat, hid), "dirs", spec(hid, dirs=["/tmp"])), "")


class ExtraArgvDecides(unittest.TestCase):
    """Words after `--` reach the agent: the lane class reads the final
    agent-side argv, never the lane table alone."""

    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()

    def test_extra_bypass_is_no_limit(self):
        h = hm.harness_by_id(self.cat, "claude")
        self.assertEqual(
            cls(self.cat, h, "lane",
                spec("claude", lane="green", extra=["--dangerously-skip-permissions"]),
                self.root), "")
        h = hm.harness_by_id(self.cat, "codex")
        for extra in (["--sandbox", "danger-full-access"], ["--yolo"],
                      ["-sdanger-full-access"], ["-s=danger-full-access"],
                      ["-c", "sandbox_mode=danger-full-access"]):
            with self.subTest(extra=extra):
                self.assertEqual(
                    cls(self.cat, h, "lane", spec("codex", lane="green", extra=extra), self.root), "")
        # the sheet says "no limit", never a protective class
        body, _, _, _ = hm.sheet_body(
            self.cat, hm.harness_by_id(self.cat, "claude"),
            spec("claude", name="p", lane="green", extra=["--dangerously-skip-permissions"]),
            self.root, cols=80)
        self.assertIn("     permissions    green · no limit", body)

    def test_codex_profile_without_a_sandbox_flag_is_requested(self):
        self.cat["lanes"]["codex"]["green"] = []
        h = hm.harness_by_id(self.cat, "codex")
        for extra, want in ((["-c", "default_permissions=dev"], "requested"),
                            (["-c", "sandbox_mode=read-only", "-c", "default_permissions=dev"], "requested"),
                            (["-c", "default_permissions=:danger-full-access"], ""),
                            (["-c", "sandbox_mode=read-only"], "requested")):
            with self.subTest(extra=extra):
                self.assertEqual(
                    cls(self.cat, h, "lane", spec("codex", lane="green", extra=extra), self.root), want)

    def test_the_seed_codex_sheet_carries_the_caveat(self):
        h = hm.harness_by_id(self.cat, "codex")
        for lane, note in (("green", "codex permission profiles are ignored"),
                           ("red", "codex runs with no sandbox")):
            cmd = hm.sheet_body(self.cat, h, spec("codex", name="p", lane=lane), self.root, cols=80)[3]
            with self.subTest(lane=lane):
                self.assertTrue(any(note in line for line in cmd), cmd)

    def test_extra_dash_words_cap_the_class(self):
        # any passthrough word that reads as a flag could re-set the lane —
        # the sheet vouches for nothing it could change, known flag or not
        h = hm.harness_by_id(self.cat, "claude")
        self.assertEqual(
            cls(self.cat, h, "lane", spec("claude", lane="green", extra=["--verbose"]), self.root),
            "requested")
        # words without a leading "-" (a prompt) change nothing
        self.assertEqual(
            cls(self.cat, h, "lane",
                spec("claude", lane="green", extra=["fix", "the", "tests"]), self.root),
            "agent")

    def test_extra_permission_flag_caps_the_lane(self):
        h = hm.harness_by_id(self.cat, "claude")
        # a second permission flag in the passthrough is a flag the lane's own
        # argv cannot vouch for — requested, whatever value it carries
        self.assertEqual(cls(self.cat, h, "lane",
                             spec("claude", lane="green", extra=["--permission-mode", "plan"]),
                             self.root), "requested")
        self.assertEqual(cls(self.cat, h, "lane",
                             spec("claude", lane="green", extra=["--permission-mode", "bogus"]),
                             self.root), "requested")
        self.assertEqual(cls(self.cat, h, "lane",
                             spec("claude", lane="green", extra=["--permission-mode=bogus"]),
                             self.root), "requested")

    def test_tools_lane_conflict_overwrites_the_lane(self):
        # pi's tools allow flag is the same word as its permission flag, and
        # the agent takes the last one — so the class is the lane's only when
        # the value in force is still the lane's own
        h = hm.harness_by_id(self.cat, "pi")
        self.assertEqual(cls(self.cat, h, "lane",
                             spec("pi", lane="green", allow="read,write"), self.root), "requested")
        self.assertEqual(cls(self.cat, h, "lane",
                             spec("pi", lane="green", allow="read"), self.root), "agent")
        self.assertEqual(cls(self.cat, h, "lane",
                             spec("pi", lane="green", allow="*"), self.root), "requested")


class PermissionFlagTable(unittest.TestCase):
    """kind -> permission flag -> accepted non-bypass values; everything else
    is merely requested."""

    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()

    def lane_with(self, hid, argv):
        h = hm.harness_by_id(self.cat, hid)
        self.cat["lanes"][h["kind"]]["green"] = argv
        return cls(self.cat, h, "lane", spec(hid, lane="green"), self.root)

    def test_claude_permission_mode(self):
        self.assertEqual(self.lane_with("claude", ["--permission-mode", "plan"]), "agent")
        # claude documents only the separate form — a glued =value is not vouched for
        self.assertEqual(self.lane_with("claude", ["--permission-mode=acceptEdits"]), "requested")
        self.assertEqual(self.lane_with("claude", ["--permission-mode", "bogus"]), "requested")
        self.assertEqual(self.lane_with("claude", ["--permission-mode=bogus"]), "requested")
        self.assertEqual(self.lane_with("claude", ["--permission-mode"]), "requested")
        # argv with no flag known to be a permission flag for the kind
        self.assertEqual(self.lane_with("claude", ["--verbose"]), "requested")

    def test_grok_and_omp(self):
        self.assertEqual(self.lane_with("grok", ["--permission-mode", "auto"]), "agent")
        # grok's parser is clap — the --flag=value spelling reads the same
        self.assertEqual(self.lane_with("grok", ["--permission-mode=auto"]), "agent")
        self.assertEqual(self.lane_with("grok", ["--permission-mode", "bogus"]), "requested")
        self.assertEqual(self.lane_with("omp", ["--approval-mode", "always-ask"]), "agent")
        self.assertEqual(self.lane_with("omp", ["--approval-mode=always-ask"]), "requested")
        self.assertEqual(self.lane_with("omp", ["--approval-mode", "bogus"]), "requested")
        self.assertEqual(self.lane_with("omp", ["--approval-mode", "yolo"]), "")

    def test_pi_tools(self):
        self.assertEqual(self.lane_with("pi", ["--tools", "read,shell"]), "agent")
        # pi's parser files --tools=read under unknown flags; only the separate form reads
        self.assertEqual(self.lane_with("pi", ["--tools=read,shell"]), "requested")
        self.assertEqual(self.lane_with("pi", ["--tools", "read, write"]), "requested")
        self.assertEqual(self.lane_with("pi", ["--tools", ""]), "requested")
        self.assertEqual(self.lane_with("pi", ["--verbose"]), "requested")

    def test_kind_with_no_table_entry_is_requested(self):
        self.cat["lanes"]["zork"] = {"green": ["--permission-mode", "plan"]}
        z = {"id": "zork", "kind": "zork"}
        self.assertEqual(cls(self.cat, z, "lane", spec("zork", lane="green"), self.root),
                         "requested")


class WrapperRows(unittest.TestCase):
    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()
        self.h = {"id": "lob", "kind": "pi", "command": "/usr/local/libexec/lob",
                  "lane": "green", "add_dir_flag": "--dir"}

    def test_wrapper_lane_class(self):
        # the row's own lane appends argv the script may ignore: requested.
        # A lane that appended nothing asks for nothing: no limit, per docs.
        for lane, want in (("green", "requested"), ("yellow", ""), ("red", "")):
            with self.subTest(lane=lane):
                self.assertEqual(cls(self.cat, self.h, "lane", spec("lob", lane=lane), self.root),
                                 want)

    def test_wrapper_allow_is_requested(self):
        self.assertEqual(cls(self.cat, self.h, "allow", spec("lob", allow="read"), self.root),
                         "requested")

    def test_wrapper_bypass_is_no_limit(self):
        # a bypass in the argv the wrapper actually gets is no limit —
        # classified before the 'script may ignore it' caveat applies
        h = {"id": "lob", "kind": "claude", "command": "/x/lob", "lane": "red"}
        self.assertEqual(cls(self.cat, h, "lane", spec("lob", lane="red"), self.root), "")
        self.assertEqual(cls(self.cat, self.h, "lane",
                             spec("lob", lane="green", extra=["--yolo"]), self.root), "")
        self.assertEqual(cls(self.cat, self.h, "lane", spec("lob", lane="green"), self.root),
                         "requested")


class LaneCaveat(unittest.TestCase):
    """lane_caveat sees the agent-side command, never the confined one:
    `nono run … --` and `agent-run <user> --` put a `--` before the flags
    the caveat scans, so the caveat would vanish exactly when a wall is up."""

    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()
        self._color = mock.patch.object(hm, "color_on", return_value=False)
        self._color.start()
        self.addCleanup(self._color.stop)

    def recorded_argv(self, h, **kw):
        seen = []
        with mock.patch.object(hm, "lane_caveat",
                               lambda hh, argv: seen.append(list(argv)) or "a caveat",
                               create=True):
            hm.sheet_body(self.cat, h, spec(h["id"], name="w", **kw), self.root, cols=80)
        self.assertTrue(seen, "lane_caveat was not consulted")
        return seen[0]

    def test_plain_launch(self):
        argv = self.recorded_argv({"id": "w", "kind": "pi", "models": []}, lane="green")
        self.assertEqual(argv, ["pi", "--tools", "read"])

    def test_behind_a_nono_wall(self):
        import shutil
        real_which = shutil.which
        which = mock.patch.object(hm.shutil, "which",
                                  lambda name: "/x/nono" if name == "nono" else real_which(name))
        h = {"id": "w", "kind": "pi", "unix_user": ME, "nono_profile": "/x.json", "models": []}
        with which, mock.patch.object(hm, "_wall_file_problem", return_value=""):
            argv = self.recorded_argv(h, lane="green")
        self.assertEqual(argv, ["pi", "--tools", "read"])

    def test_behind_an_account_drop(self):
        import shutil
        real_which = shutil.which
        which = mock.patch.object(
            hm.shutil, "which",
            lambda name: {"nono": "/x/nono", "agent-run": "/x/agent-run"}.get(name, real_which(name)))
        h = {"id": "w", "kind": "pi", "unix_user": EXISTING_OTHER,
             "nono_profile": "/x.json", "models": []}
        with which, mock.patch.object(hm, "_wall_file_problem", return_value=""):
            argv = self.recorded_argv(h, lane="green")
        self.assertEqual(argv, ["pi", "--tools", "read"])


class RunsAs(unittest.TestCase):
    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()

    def h(self, **kw):
        return {"id": "w", "kind": "pi", **kw}

    def test_real_drop_is_os(self):
        self.assertEqual(cls(self.cat, self.h(unix_user=EXISTING_OTHER, nono_profile="/x.json"),
                             "runs_as", spec("w"), self.root), "os")

    def test_unknown_account_is_requested(self):
        # An account this host cannot name is unverifiable: claim less, and the
        # launch itself still refuses (unix_confine exits "not on this host").
        for kw in ({"unix_user": OTHER_UID, "nono_profile": "/x.json"}, {"unix_user": OTHER_UID}):
            with self.subTest(**kw):
                self.assertEqual(cls(self.cat, self.h(**kw), "runs_as", spec("w"), self.root),
                                 "requested")

    def test_nono_on_own_account_is_os(self):
        h = self.h(unix_user=ME, nono_profile="/x.json")
        self.assertEqual(cls(self.cat, h, "runs_as", spec("w"), self.root), "os")

    def test_own_account_no_wall_is_no_limit(self):
        h = self.h(unix_user=ME)
        self.assertEqual(cls(self.cat, h, "runs_as", spec("w"), self.root), "")

    def test_door_is_requested_not_os(self):
        # The command raises its own sandbox; cowbell does not verify it.
        h = self.h(unix_user=OTHER_UID, wall="door")
        self.assertEqual(cls(self.cat, h, "runs_as", spec("w"), self.root), "requested")

    def test_place_and_defaults_levels(self):
        cat = {**self.cat,
               "places": {"lab": {"cwd": self.root, "unix_user": EXISTING_OTHER, "nono_profile": "/x"}},
               "defaults": {**self.cat.get("defaults", {}), "unix_user": ME, "nono_profile": "/x"}}
        h = self.h()
        self.assertEqual(cls(cat, h, "runs_as", spec("w"), self.root), "os")  # place level
        self.assertEqual(cls(cat, h, "runs_as", spec("w"), tempfile.mkdtemp()), "os")  # defaults


class EnforceOverride(unittest.TestCase):
    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()

    def test_override_may_lower(self):
        h = {**hm.harness_by_id(self.cat, "codex"), "enforce": {"lane": "agent"}}
        self.assertEqual(cls(self.cat, h, "lane", spec("codex", lane="yellow"), self.root), "agent")
        h["enforce"] = {"lane": "requested"}
        self.assertEqual(cls(self.cat, h, "lane", spec("codex", lane="yellow"), self.root),
                         "requested")

    def test_override_may_never_raise(self):
        h = {**hm.harness_by_id(self.cat, "claude"), "enforce": {"lane": "os"}}
        self.assertEqual(cls(self.cat, h, "lane", spec("claude", lane="green"), self.root), "agent")
        # raising from a row that sets no limit is refused too
        pi = {**hm.harness_by_id(self.cat, "pi"), "enforce": {"runs_as": "os"}}
        self.assertEqual(cls(self.cat, pi, "runs_as", spec("pi"), self.root), "")

    def test_check_warns_on_bad_enforce(self):
        rows = [
            {"id": "a", "kind": "claude", "enforce": "agent"},
            {"id": "b", "kind": "claude", "enforce": {"lane": "kernel"}},
            {"id": "c", "kind": "claude", "enforce": {"lane": "os"}},
            {"id": "d", "kind": "claude", "enforce": {"bogus": "agent"}},
            {"id": "e", "kind": "codex", "enforce": {"lane": "agent"}},
        ]
        cat = {**self.cat, "harness": rows}
        buf = io.StringIO()
        with mock.patch.object(hm, "installed", return_value=False):
            with contextlib.redirect_stdout(buf):
                rc = hm.cmd_catalog_check(cat)
        out = buf.getvalue()
        self.assertEqual(rc, 0, out)
        self.assertIn("harness a: enforce must be a table", out)
        self.assertIn("harness b: enforce.lane 'kernel' is not a class", out)
        self.assertIn("harness c: enforce.lane 'os' raises", out)
        self.assertIn("harness d: enforce.bogus is not a limit row", out)
        self.assertNotIn("harness e:", out)  # a lowering is fine


class SheetTags(unittest.TestCase):
    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()
        self._color = mock.patch.object(hm, "color_on", return_value=False)
        self._color.start()
        self.addCleanup(self._color.stop)

    def body(self, hid, lane="yellow", cols=56, **kw):
        h = hm.harness_by_id(self.cat, hid)
        return hm.sheet_body(self.cat, h, spec(hid, name="probe", lane=lane, **kw),
                             self.root, mode="tab", cols=cols)

    def test_tags_plain_at_56_and_80(self):
        for cols in (56, 80):
            body, _, _, _ = self.body("claude", "yellow", cols)
            self.assertIn("     permissions    yellow · agent", body)
            self.assertTrue(all(len(ln) <= cols or ln.startswith("  ") for ln in body),
                            body)
            body, _, _, _ = self.body("codex", "yellow", cols)
            self.assertIn("     permissions    yellow · os, with exceptions", body)
            body, _, _, _ = self.body("claude", "red", cols)
            self.assertIn("     permissions    red · no limit", body)

    def test_dirs_and_wrapper_tags(self):
        body, _, _, _ = self.body("claude", "yellow", 56, dirs=["/tmp"])
        self.assertIn("     also in        /tmp", body)
        cat = {**self.cat, "harness": [{"id": "lob", "kind": "pi",
                                        "command": "/x/lob", "lane": "green"}]}
        body, _, _, _ = hm.sheet_body(cat, cat["harness"][0],
                                      spec("lob", name="w", lane="green"), self.root, cols=80)
        self.assertIn("     permissions    green · requested", body)

    def test_runs_as_tags(self):
        h = {"id": "w", "kind": "pi", "unix_user": EXISTING_OTHER, "nono_profile": "/x"}
        body, _, _, _ = hm.sheet_body(self.cat, h, spec("w", name="w", lane="green"),
                                      self.root, cols=80)
        self.assertIn(f"     runs as        {EXISTING_OTHER} · os", body)
        # An account that does not exist here is only requested, never os.
        h = {"id": "w", "kind": "pi", "unix_user": OTHER_UID, "nono_profile": "/x"}
        body, _, _, _ = hm.sheet_body(self.cat, h, spec("w", name="w", lane="green"),
                                      self.root, cols=80)
        self.assertIn(f"     runs as        {OTHER_UID} · requested", body)
        # A door keeps its own wording, plus "not verified" when it fits.
        h["wall"], h["nono_profile"] = "door", None
        body, _, _, _ = hm.sheet_body(self.cat, h, spec("w", name="w", lane="green"),
                                      self.root, cols=80)
        self.assertIn(f"     runs as        {OTHER_UID} · door (own sandbox, not verified)", body)
        body, _, _, _ = hm.sheet_body(self.cat, h, spec("w", name="w", lane="green"),
                                      self.root, cols=56)
        self.assertIn(f"     runs as        {OTHER_UID} · door (own sandbox)", body)
        self.assertNotIn("not verified", "\n".join(body))
        # A short enough account name lets the longer tag fit inside 56 columns.
        h["unix_user"] = "g"
        body, _, _, _ = hm.sheet_body(self.cat, h, spec("w", name="w", lane="green"),
                                      self.root, cols=56)
        self.assertIn("     runs as        g · door (own sandbox, not verified)", body)


class DryRun(unittest.TestCase):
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

    def _patches(self):
        return (mock.patch.object(hm, "installed", return_value=True),
                mock.patch.object(hm, "seat_file", return_value=None),
                mock.patch.object(hm, "trust_available", return_value=False),
                mock.patch.object(hm, "launch"),
                mock.patch.object(hm, "run_requires"),
                mock.patch.object(hm, "ensure_accepted"))

    def test_dry_run_prints_sheet_and_command_and_starts_nothing(self):
        pi, sf, ta, launch, rr, ea = self._patches()
        with pi, sf, ta, launch as lch, rr as req, ea as acc:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                hm.cmd_new(self.ctx, self.cat, "claude", lane="green", dry_run=True)
        out = buf.getvalue()
        self.assertIn("permissions    green · agent", out)
        self.assertIn("$ claude", out)
        lch.assert_not_called()
        req.assert_not_called()
        acc.assert_not_called()
        state = self.tmp / "state"
        self.assertEqual(list(state.iterdir()) if state.is_dir() else [], [])
        self.assertFalse((state / "roster.json").exists())

    def test_dry_run_flag_reaches_cmd_new(self):
        captured = {}
        with mock.patch.object(hm, "load_catalog", return_value=self.cat), \
                mock.patch.object(hm, "choose_host", return_value=self.ctx), \
                mock.patch.object(hm, "cmd_new", lambda *a, **kw: captured.update(kw)):
            rc = hm.main(["new", "claude", "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertTrue(captured.get("dry_run"))
        with mock.patch.object(hm, "load_catalog", return_value=self.cat), \
                mock.patch.object(hm, "choose_host", return_value=self.ctx), \
                mock.patch.object(hm, "cmd_new", lambda *a, **kw: captured.update(kw)):
            rc = hm.main(["new", "--harness", "claude", "--dry-run"])
        self.assertEqual(rc, 0)

    def test_dry_run_still_reports_refusals(self):
        pi, sf, ta, launch, rr, ea = self._patches()
        # place rules refuse
        cat = {**self.cat, "places": {"lab": {"cwd": self.root, "allow_harness": ["other"]}}}
        with pi, sf, ta, launch, rr, ea:
            with self.assertRaises(SystemExit):
                hm.cmd_new(self.ctx, cat, "claude", lane="green", dry_run=True)
        # trust gate refuses
        with pi, sf, ta, launch, rr, ea, \
                mock.patch.object(hm, "trust_match",
                                  return_value={"verdict": "blocked", "flag": "x", "exit": 9}):
            with self.assertRaises(SystemExit) as cm:
                hm.cmd_new(self.ctx, self.cat, "claude", lane="green", dry_run=True)
        self.assertIn("refused", str(cm.exception))
        # a missing wall prints the refusal in the command area, then exits 1
        h = {"id": "w", "kind": "pi", "unix_user": EXISTING_OTHER, "trust_tool": "w", "models": []}
        cat = {**self.cat, "harness": self.cat["harness"] + [h]}
        with pi, sf, ta, launch as lch, rr, ea:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                with self.assertRaises(SystemExit) as cm:
                    hm.cmd_new(self.ctx, cat, "w", lane="green", dry_run=True)
        self.assertIn("refused", buf.getvalue())      # the sheet still printed
        self.assertIn("refused", str(cm.exception))   # the SystemExit carries the reason to stderr
        lch.assert_not_called()

    def test_dry_run_not_installed_prints_sheet_then_exits(self):
        # `new codex --dry-run` on a machine without codex: the sheet, then
        # the reason on the way out, exit nonzero — not a bare "not installed".
        sf, ta = (mock.patch.object(hm, "seat_file", return_value=None),
                  mock.patch.object(hm, "trust_available", return_value=False))
        with mock.patch.object(hm, "installed", return_value=False), sf, ta, \
                mock.patch.object(hm, "launch") as lch, \
                mock.patch.object(hm, "run_requires") as req, \
                mock.patch.object(hm, "ensure_accepted") as acc:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                with self.assertRaises(SystemExit) as cm:
                    hm.cmd_new(self.ctx, self.cat, "claude", lane="green", dry_run=True)
        out = buf.getvalue()
        self.assertIn("permissions    green · agent", out)
        self.assertIn("$ claude", out)
        self.assertIn("not installed", str(cm.exception))
        lch.assert_not_called()
        req.assert_not_called()
        acc.assert_not_called()

    def test_dry_run_refused_profile_prints_sheet_then_exits(self):
        h = {"id": "w", "kind": "pi", "unix_user": EXISTING_OTHER,
             "nono_profile": "not-absolute.json", "trust_tool": "w", "models": []}
        cat = {**self.cat, "harness": self.cat["harness"] + [h]}
        pi, sf, ta, launch, rr, ea = self._patches()
        with pi, sf, ta, launch as lch, rr, ea:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                with self.assertRaises(SystemExit) as cm:
                    hm.cmd_new(self.ctx, cat, "w", lane="green", dry_run=True)
        self.assertIn("permissions    green · agent", buf.getvalue())
        self.assertIn("refused", str(cm.exception))
        lch.assert_not_called()

    def test_dry_run_seeds_like_any_command(self):
        # A dry run loads the catalog like every command: on a fresh machine
        # that seeds the config copy, and the next load splices seed ids and
        # leaves the seed-fill marker. `cowbell catalog` writes the same files.
        def run(argv, tmp):
            env = {"COWBELL_CONFIG_DIR": str(tmp / "cfg"), "COWBELL_STATE_DIR": str(tmp / "state")}
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(hm, "choose_host", return_value=self.ctx), \
                    mock.patch.object(hm, "installed", return_value=True), \
                    mock.patch.object(hm, "seat_file", return_value=None), \
                    mock.patch.object(hm, "trust_available", return_value=False), \
                    mock.patch.object(hm, "launch") as lch, \
                    mock.patch.object(hm, "run_requires"), \
                    mock.patch.object(hm, "ensure_accepted"):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(hm.main(argv), 0)
            lch.assert_not_called()
            return sorted(str(p.relative_to(tmp)) for p in tmp.rglob("*") if p.is_file())

        dry, cat = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        self.assertEqual(run(["new", "claude", "--dry-run"], dry), run(["catalog"], cat))
        self.assertTrue((dry / "cfg" / "harnesses.toml").is_file())
        self.assertTrue((cat / "cfg" / "harnesses.toml").is_file())
        # second run: the seed ids already copied are marked considered
        self.assertEqual(run(["new", "claude", "--dry-run"], dry), run(["catalog"], cat))
        self.assertTrue((dry / "state" / "seed-fill.json").is_file())
        self.assertTrue((cat / "state" / "seed-fill.json").is_file())


if __name__ == "__main__":
    unittest.main()
