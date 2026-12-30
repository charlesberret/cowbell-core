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
        lanes["green"] = ["--ask-for-approval", "never"]
        self.assertEqual(cls(cat, h, "lane", spec("codex", lane="green"), self.root), "agent")

    def test_hand_edited_argv_falls_weaker_never_os(self):
        cat = load_seed()
        # A claude lane edited to argv we do not parse stays at agent, never os.
        h = hm.harness_by_id(cat, "claude")
        cat["lanes"]["claude"]["green"] = ["--sandbox", "read-only"]
        self.assertEqual(cls(cat, h, "lane", spec("claude", lane="green"), self.root), "agent")
        # An unknown kind with flags is at most agent-honoured.
        cat["lanes"]["zork"] = {"green": ["--wall", "hard"]}
        z = {"id": "zork", "kind": "zork"}
        self.assertEqual(cls(cat, z, "lane", spec("zork", lane="green"), self.root), "agent")

    def test_allow_deny_dirs(self):
        h = hm.harness_by_id(self.cat, "claude")
        self.assertEqual(cls(self.cat, h, "allow", spec("claude", allow="Read")), "agent")
        self.assertEqual(cls(self.cat, h, "deny", spec("claude", deny="Bash")), "agent")
        self.assertEqual(cls(self.cat, h, "allow", spec("claude")), "")
        no_flag = dict(h); no_flag.pop("tools_allow_flag", None)
        self.assertEqual(cls(self.cat, no_flag, "allow", spec("claude", allow="Read")), "requested")
        self.assertEqual(cls(self.cat, h, "dirs", spec("claude", dirs=["/tmp"])), "agent")
        self.assertEqual(cls(self.cat, h, "dirs", spec("claude")), "")


class WrapperRows(unittest.TestCase):
    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()
        self.h = {"id": "lob", "kind": "pi", "command": "/usr/local/libexec/lob",
                  "lane": "green", "add_dir_flag": "--dir"}

    def test_wrapper_lane_is_requested(self):
        for lane in ("green", "yellow", "red"):
            with self.subTest(lane=lane):
                self.assertEqual(cls(self.cat, self.h, "lane", spec("lob", lane=lane), self.root),
                                 "requested")

    def test_wrapper_dirs_and_allow_are_requested(self):
        self.assertEqual(cls(self.cat, self.h, "dirs", spec("lob", dirs=["/tmp"]), self.root),
                         "requested")
        self.assertEqual(cls(self.cat, self.h, "allow", spec("lob", allow="read"), self.root),
                         "requested")


class RunsAs(unittest.TestCase):
    def setUp(self):
        self.cat = load_seed()
        self.root = tempfile.mkdtemp()

    def h(self, **kw):
        return {"id": "w", "kind": "pi", **kw}

    def test_real_drop_is_os(self):
        self.assertEqual(cls(self.cat, self.h(unix_user=OTHER_UID, nono_profile="/x.json"),
                             "runs_as", spec("w"), self.root), "os")

    def test_nono_on_own_account_is_os(self):
        h = self.h(unix_user=ME, nono_profile="/x.json")
        self.assertEqual(cls(self.cat, h, "runs_as", spec("w"), self.root), "os")

    def test_own_account_no_wall_is_no_limit(self):
        h = self.h(unix_user=ME)
        self.assertEqual(cls(self.cat, h, "runs_as", spec("w"), self.root), "")

    def test_door_classes_as_own_code_not_os(self):
        h = self.h(unix_user=OTHER_UID, wall="door")
        self.assertEqual(cls(self.cat, h, "runs_as", spec("w"), self.root), "agent")

    def test_place_and_defaults_levels(self):
        cat = {**self.cat,
               "places": {"lab": {"cwd": self.root, "unix_user": OTHER_UID, "nono_profile": "/x"}},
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
            self.assertIn("     permissions    yellow · os", body)
            body, _, _, _ = self.body("claude", "red", cols)
            self.assertIn("     permissions    red · no limit", body)

    def test_dirs_and_wrapper_tags(self):
        body, _, _, _ = self.body("claude", "yellow", 56, dirs=["/tmp"])
        self.assertIn("     also in        /tmp · agent", body)
        cat = {**self.cat, "harness": [{"id": "lob", "kind": "pi",
                                        "command": "/x/lob", "lane": "green"}]}
        body, _, _, _ = hm.sheet_body(cat, cat["harness"][0],
                                      spec("lob", name="w", lane="green"), self.root, cols=80)
        self.assertIn("     permissions    green · requested", body)

    def test_runs_as_tags(self):
        h = {"id": "w", "kind": "pi", "unix_user": OTHER_UID, "nono_profile": "/x"}
        body, _, _, _ = hm.sheet_body(self.cat, h, spec("w", name="w", lane="green"),
                                      self.root, cols=80)
        self.assertIn(f"     runs as        {OTHER_UID} · os", body)
        h["wall"], h["nono_profile"] = "door", None
        body, _, _, _ = hm.sheet_body(self.cat, h, spec("w", name="w", lane="green"),
                                      self.root, cols=80)
        self.assertIn(f"     runs as        {OTHER_UID} · door (own sandbox)", body)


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
        # a missing wall prints the refusal in the command area and exits 0
        h = {"id": "w", "kind": "pi", "unix_user": EXISTING_OTHER, "trust_tool": "w", "models": []}
        cat = {**self.cat, "harness": self.cat["harness"] + [h]}
        with pi, sf, ta, launch as lch, rr, ea:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                hm.cmd_new(self.ctx, cat, "w", lane="green", dry_run=True)
        self.assertIn("refused", buf.getvalue())
        lch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
