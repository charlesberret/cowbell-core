"""The resume boundary: a roster row records the account (`uid`) and wall
(`wall`) a sitting launched under; cmd_enter re-resolves them at resume and
refuses when either changed. Account lookups and the launch seams are stubbed —
no privileges are dropped for real.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cowbell as hm  # noqa: E402

WALLED = {
    "id": "walled", "kind": "claude", "family": "x", "egress": "local",
    "trust_tool": "claude", "models": [], "resume": ["--resume"],
    "unix_user": "lab", "nono_profile": "/etc/walls/lab.json",
}
CAT = {"defaults": {"lane": "yellow"}, "lanes": {}, "harness": [WALLED]}


def cat_with(**hkw):
    """CAT with the WALLED harness edited; drop=(keys) removes fields."""
    h = dict(WALLED)
    for k in hkw.pop("drop", ()):
        h.pop(k, None)
    h.update(hkw)
    return {**CAT, "harness": [h]}


class _Live(hm.LiveSource):
    """Agents/panes cmd_enter is told about; herdr=False unless a test sets it."""

    def __init__(self, agents=(), panes=(), snap=None):
        self._agents, self._panes, self._snap = list(agents), list(panes), snap or {}
        self.focused = []

    def agents(self):
        return list(self._agents)

    def panes(self):
        return list(self._panes)

    def snapshot(self):
        return self._snap

    def agent(self, name):
        return next((a for a in self._agents if a.get("name") == name), None)

    def focus(self, row):
        self.focused.append(row)
        return f"focused {row.get('name')} in {row.get('pane_id')}"


class _Launch(hm.HostLaunch):
    """The launch seam, spied: start() records and returns a pane."""

    def __init__(self):
        self.calls = []

    def start(self, cat, h, name, root, ctx, *args, **kw):
        self.calls.append({"name": name, "root": root, "args": args, "kw": kw})
        return {"pane_id": "w1:p9"}


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.realpath(self.tmp.name)
        self.state = Path(self.tmp.name) / "state"
        self.state.mkdir()
        self._saved_state = os.environ.get("COWBELL_STATE_DIR")
        os.environ["COWBELL_STATE_DIR"] = str(self.state)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        os.environ.pop("COWBELL_STATE_DIR", None)
        if self._saved_state is not None:
            os.environ["COWBELL_STATE_DIR"] = self._saved_state

    def _ctx(self, live=None):
        self.spy = _Launch()
        return hm.Ctx(cwd=self.root, mode="here", live=live or _Live(), launch=self.spy)

    def _row(self, **kw):
        r = {"name": "sess", "cwd": self.root, "harness": "walled", "kind": "claude",
             "model": "", "lane": "", "allow": "", "deny": "", "seat": "",
             "session_id": "s1", "pane_id": "",
             "uid": "lab", "wall": "/etc/walls/lab.json"}
        r.update(kw)
        return r


class ConfineTarget(_Base):
    """confine_target resolves account/profile/door without the host checks."""

    def test_returns_the_resolution(self):
        t = hm.confine_target(CAT, self.root, WALLED)
        self.assertEqual((t["uid"], t["wall"], t["prof"], t["door"], t["port"]),
                         ("lab", "/etc/walls/lab.json", "/etc/walls/lab.json", False, None))
        # no pwd/shutil.which stubs: the account is not looked up here

    def test_place_beats_defaults(self):
        cat = {**CAT, "defaults": {"unix_user": "d", "nono_profile": "/d.json"},
               "places": {"lab": {"cwd": self.root, "unix_user": "p", "nono_profile": "/p.json"}}}
        t = hm.confine_target(cat, self.root)
        self.assertEqual((t["uid"], t["wall"]), ("p", "/p.json"))

    def test_a_profile_with_no_uid_is_no_wall(self):
        cat = {**CAT, "defaults": {"nono_profile": "/d.json"}}
        t = hm.confine_target(cat, self.root)
        self.assertEqual((t["uid"], t["wall"]), ("", ""))  # the profile never wraps

    def test_door_resolves_as_wall(self):
        h = {**WALLED, "wall": "door", "command": "/nonexistent/door"}
        h.pop("nono_profile")
        t = hm.confine_target(cat_with(wall="door", command="/nonexistent/door", drop=("nono_profile",)),
                              self.root, h)
        self.assertEqual((t["uid"], t["wall"]), ("lab", "door:/nonexistent/door"))

    def test_recorded_boundary_swallows_a_refusal(self):
        bad = cat_with(wall="bogus")
        self.assertEqual(hm._recorded_boundary(bad, self.root, bad["harness"][0]), {})
        self.assertEqual(hm._recorded_boundary(None, self.root, WALLED), {})


class BoundaryRecord(_Base):
    """Only launches cowbell made record uid/wall; other writers carry neither key."""

    def test_record_here(self):
        hm._record_here(WALLED, "sess", self.root, "", "", "", "", None, "s1",
                        ["agent-run", "lab", "--", "claude"], "w1:p1", cat=CAT)
        row = hm.load_roster()[-1]
        self.assertEqual((row["uid"], row["wall"]), ("lab", "/etc/walls/lab.json"))

    def test_spawn_here(self):
        captured = {}

        def fake_popen(argv, **kw):
            captured["argv"] = argv
            proc = mock.Mock()
            proc.pid = 5150
            return proc

        pw = mock.Mock(pw_uid=4242, pw_dir="/nonexistent-home", pw_name="lab")
        which = {"agent-run": "/usr/local/bin/agent-run", "nono": "/usr/bin/nono"}
        with mock.patch("pwd.getpwnam", return_value=pw), \
             mock.patch.object(hm.os, "geteuid", return_value=0), \
             mock.patch.object(hm.shutil, "which", side_effect=lambda n: which.get(n)), \
             mock.patch.object(hm, "_wall_file_problem", return_value=""), \
             mock.patch.object(hm.subprocess, "Popen", side_effect=fake_popen), \
             mock.patch.object(hm, "save_roster", side_effect=lambda rows: captured.update(rows=rows)), \
             mock.patch.object(hm, "load_roster", return_value=[]):
            hm.spawn_here(CAT, WALLED, "sess", self.root, hm.Ctx(cwd=self.root))
        row = captured["rows"][-1]
        self.assertEqual((row["uid"], row["wall"]), ("lab", "/etc/walls/lab.json"))
        self.assertEqual(captured["argv"][0], "/usr/local/bin/agent-run")

    def test_raise_harness(self):
        captured = {}
        pw = mock.Mock(pw_uid=4242, pw_dir="/nonexistent-home", pw_name="lab")
        which = {"agent-run": "/usr/local/bin/agent-run", "nono": "/usr/bin/nono"}
        with mock.patch("pwd.getpwnam", return_value=pw), \
             mock.patch.object(hm.os, "geteuid", return_value=0), \
             mock.patch.object(hm.shutil, "which", side_effect=lambda n: which.get(n)), \
             mock.patch.object(hm, "_wall_file_problem", return_value=""), \
             mock.patch.object(hm, "wait_shell"), \
             mock.patch.object(hm, "create_tab",
                               return_value={"pane_id": "w1:p1", "tab_id": "w1:t1", "workspace_id": "w1"}), \
             mock.patch.object(hm, "pick_workspace", return_value="w1"), \
             mock.patch.object(hm, "herdr", return_value={}), \
             mock.patch.object(hm, "report_identity"), \
             mock.patch.object(hm, "mark_harness"), \
             mock.patch.object(hm, "save_roster", side_effect=lambda rows: captured.update(rows=rows)), \
             mock.patch.object(hm, "load_roster", return_value=[]):
            hm.raise_harness(CAT, WALLED, "sess", self.root, hm.Ctx(cwd=self.root))
        row = captured["rows"][-1]
        self.assertEqual((row["uid"], row["wall"]), ("lab", "/etc/walls/lab.json"))

    def test_cmd_adopt_records_neither_key(self):
        a = {"pane_id": "w1:p9", "agent": "claude", "cwd": self.root, "tab_id": "w1:t1",
             "agent_session": {"value": "s9"}, "terminal_title_stripped": "claude"}
        live = _Live(agents=[a], snap={"agents": [a], "tabs": [{"tab_id": "w1:t1", "label": "sess"}]})
        ctx = hm.Ctx(cwd=self.root, mode="here", live=live)
        with mock.patch.object(hm, "report_identity"), contextlib.redirect_stdout(io.StringIO()):
            out = hm.cmd_adopt(ctx, CAT, name="sess")
        self.assertNotIn("uid", out)
        self.assertNotIn("wall", out)

    def test_cmd_adopt_keeps_a_pair_the_session_already_has(self):
        # the adopt replaces the row that claims the pane; the pair the launch
        # wrote for this session survives on the new row
        old = self._row(name="old", session_id="s9", pane_id="w1:p9")
        (self.state / "roster.json").write_text(json.dumps({"schema": 1, "harnesses": [old]}))
        a = {"pane_id": "w1:p9", "agent": "claude", "cwd": self.root, "tab_id": "w1:t1",
             "agent_session": {"value": "s9"}, "terminal_title_stripped": "claude"}
        live = _Live(agents=[a], snap={"agents": [a], "tabs": [{"tab_id": "w1:t1", "label": "sess"}]})
        ctx = hm.Ctx(cwd=self.root, mode="here", live=live)
        with mock.patch.object(hm, "report_identity"), contextlib.redirect_stdout(io.StringIO()):
            out = hm.cmd_adopt(ctx, CAT, name="sess")
        self.assertEqual((out["uid"], out["wall"]), ("lab", "/etc/walls/lab.json"))

    def test_remember_live(self):
        a = {"pane_id": "w1:p9", "agent": "claude", "cwd": self.root, "tab_id": "w1:t1",
             "agent_status": "idle", "agent_session": {"value": "s9"},
             "terminal_title_stripped": "claude"}
        reg = hm.build_registry(CAT, self.root, [a], [], [], home=Path(self.tmp.name))
        rows = []
        hm.remember_live(reg, rows)
        self.assertEqual(len(rows), 1)
        self.assertNotIn("uid", rows[0])
        self.assertNotIn("wall", rows[0])

    def test_remember_live_keeps_a_pair_the_session_already_has(self):
        # the same session claimed by a row bound to a second live pane: the new
        # row minted for this pane keeps the pair rather than overwrite it
        reg = {"live": [{"name": "seen", "harness": "claude", "kind": "claude", "cwd": self.root,
                         "pane_id": "w1:p9", "session_id": "s9", "on_roster": False},
                        {"name": "other", "harness": "claude", "kind": "claude", "cwd": self.root,
                         "pane_id": "w1:p7", "session_id": "sx", "on_roster": True}]}
        rows = [self._row(name="old", session_id="s9", pane_id="w1:p7")]
        with mock.patch.object(hm, "save_roster"):
            hm.remember_live(reg, rows)
        self.assertEqual(len(rows), 2)
        fresh = next(r for r in rows if r.get("pane_id") == "w1:p9")
        self.assertEqual((fresh["uid"], fresh["wall"]), ("lab", "/etc/walls/lab.json"))

    def test_remember_live_reclaim_drops_the_pair_for_a_new_session(self):
        # a cold row for s1 rebound to a live agent running s2: the pair was
        # written for s1's launch and does not carry to s2
        reg = {"live": [{"name": "sess", "harness": "claude", "kind": "claude", "cwd": self.root,
                         "pane_id": "w1:p9", "session_id": "s2", "on_roster": False}]}
        rows = [self._row(name="sess", session_id="s1", pane_id="")]
        with mock.patch.object(hm, "save_roster"):
            hm.remember_live(reg, rows)
        self.assertEqual(rows[0]["session_id"], "s2")
        self.assertNotIn("uid", rows[0])
        self.assertNotIn("wall", rows[0])

    def test_pin_session_name(self):
        target = {"session_id": "s-hist", "cwd": self.root, "harness": "walled", "kind": "claude"}
        with mock.patch.object(hm, "report_identity"), contextlib.redirect_stdout(io.StringIO()):
            hm.pin_session_name("old-name", "new-name", target=target)
        row = hm.load_roster()[-1]
        self.assertEqual(row["source"], "rename")
        self.assertNotIn("uid", row)
        self.assertNotIn("wall", row)

    def test_pin_session_name_keeps_a_pair_already_on_the_row(self):
        (self.state / "roster.json").write_text(json.dumps({"schema": 1, "harnesses": [self._row()]}))
        with mock.patch.object(hm, "report_identity"), contextlib.redirect_stdout(io.StringIO()):
            hm.pin_session_name("sess", "renamed")
        row = hm.load_roster()[-1]
        self.assertEqual(row["name"], "renamed")
        self.assertEqual((row["uid"], row["wall"]), ("lab", "/etc/walls/lab.json"))

    def test_bind_sitting_drops_the_pair_when_the_session_changes(self):
        row = self._row(session_id="s1")
        hm.bind_sitting(row, {"session_id": "s2", "kind": "claude", "cwd": self.root})
        self.assertEqual(row["session_id"], "s2")
        self.assertNotIn("uid", row)
        self.assertNotIn("wall", row)

    def test_bind_sitting_keeps_the_pair_for_the_same_session(self):
        row = self._row(session_id="s1")
        hm.bind_sitting(row, {"session_id": "s1", "kind": "claude", "cwd": self.root})
        self.assertEqual((row["uid"], row["wall"]), ("lab", "/etc/walls/lab.json"))


class ResumeBoundary(_Base):
    """cmd_enter refuses a dormant resume whose recorded boundary differs."""

    def test_unchanged_resumes(self):
        ctx = self._ctx()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok = hm.cmd_enter(ctx, CAT, "sess", self.root, target=self._row())
        self.assertTrue(ok)
        self.assertEqual(len(self.spy.calls), 1)
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1")
        self.assertIn("resumed sess", out.getvalue())

    def test_account_changed_refuses(self):
        ctx = self._ctx()
        with mock.patch.object(hm, "save_roster") as sr:
            with self.assertRaises(SystemExit) as e:
                hm.cmd_enter(ctx, cat_with(unix_user="guest"), "sess", self.root, target=self._row())
        msg = str(e.exception)
        self.assertIn("'lab'", msg)
        self.assertIn("'guest'", msg)
        self.assertIn("/etc/walls/lab.json", msg)
        self.assertIn("start a new session", msg)
        self.assertEqual(self.spy.calls, [])
        sr.assert_not_called()

    def test_wall_changed_refuses(self):
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(nono_profile="/etc/walls/other.json"), "sess", self.root,
                         target=self._row())
        msg = str(e.exception)
        self.assertIn("/etc/walls/lab.json", msg)
        self.assertIn("/etc/walls/other.json", msg)
        self.assertIn("restore the catalog entry", msg.lower())
        self.assertEqual(self.spy.calls, [])

    def test_wall_removed_refuses(self):
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(drop=("nono_profile",)), "sess", self.root, target=self._row())
        msg = str(e.exception)
        self.assertIn("/etc/walls/lab.json", msg)
        self.assertIn("with no wall", msg)
        self.assertEqual(self.spy.calls, [])

    def test_wall_added_refuses(self):
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, CAT, "sess", self.root, target=self._row(wall=""))
        msg = str(e.exception)
        self.assertIn("with no wall", msg)
        self.assertIn("/etc/walls/lab.json", msg)
        self.assertEqual(self.spy.calls, [])

    def test_door_to_profile_refuses(self):
        h = {**WALLED, "wall": "door", "command": "/nonexistent/door"}
        h.pop("nono_profile")
        cat = cat_with(wall="door", command="/nonexistent/door", drop=("nono_profile",))
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat, "sess", self.root, target=self._row())
        msg = str(e.exception)
        self.assertIn("/etc/walls/lab.json", msg)     # recorded
        self.assertIn("behind the door '/nonexistent/door'", msg)  # current
        self.assertEqual(self.spy.calls, [])

    def test_row_with_no_uid_resumes_unchecked(self):
        row = self._row()
        row.pop("uid")
        row.pop("wall")
        ctx = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, cat_with(unix_user="guest"), "sess", self.root, target=row)
        self.assertTrue(ok)                            # old row: no check at all
        self.assertEqual(len(self.spy.calls), 1)

    def test_control_characters_in_the_recorded_value(self):
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, CAT, "sess", self.root,
                         target=self._row(uid="la\x1b[2Jb", wall="w\x00all"))
        msg = str(e.exception)
        self.assertNotIn("\x1b", msg)
        self.assertNotIn("\x00", msg)
        self.assertIn("'la[2Jb'", msg)                 # cleaned, repr'd
        self.assertIn("'wall'", msg)
        self.assertEqual(self.spy.calls, [])

    def test_a_broken_catalog_surfaces_its_own_refusal(self):
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(wall="bogus"), "sess", self.root, target=self._row())
        self.assertIn('the only value is "door"', str(e.exception))

    def test_the_check_fires_before_the_sheet_opens(self):
        ctx = self._ctx()
        seen = []

        def shape(*a):
            seen.append(a)
            return None

        with self.assertRaises(SystemExit):
            hm.cmd_enter(ctx, cat_with(unix_user="guest"), "sess", self.root,
                         target=self._row(), shape=shape)
        self.assertEqual(seen, [])
        self.assertEqual(self.spy.calls, [])

    def test_a_still_running_sitting_attaches_without_the_check(self):
        live = _Live(agents=[{"pane_id": "w1:p9", "name": "sess", "agent": "claude", "cwd": self.root}])
        ctx = self._ctx(live)
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, cat_with(unix_user="guest"), "sess", self.root, target=self._row())
        self.assertTrue(ok)                            # attaching is not a resume
        self.assertEqual([a.get("pane_id") for a in live.focused], ["w1:p9"])
        self.assertEqual(self.spy.calls, [])

    def test_a_still_present_pane_is_still_a_resume(self):
        live = _Live(panes=[{"pane_id": "w1:p9"}])
        live.herdr = True
        ctx = self._ctx(live)
        with mock.patch.object(hm, "raise_harness") as rh, \
             mock.patch.object(hm, "save_roster") as sr:
            with self.assertRaises(SystemExit) as e:
                hm.cmd_enter(ctx, cat_with(unix_user="guest"), "sess", self.root,
                             target=self._row(pane_id="w1:p9"))
        self.assertIn("'lab'", str(e.exception))
        rh.assert_not_called()                         # reuse_pane resume is refused too
        sr.assert_not_called()

    def test_a_refusal_launches_nothing_and_writes_nothing(self):
        roster = [self._row()]
        (self.state / "roster.json").write_text(json.dumps({"schema": 1, "harnesses": roster}))
        before = (self.state / "roster.json").read_text()
        ctx = self._ctx()                              # no target: the roster lookup path
        with mock.patch.object(hm, "raise_harness") as rh, \
             mock.patch.object(hm, "exec_here") as ex, \
             mock.patch.object(hm, "spawn_here") as sp, \
             mock.patch.object(hm, "save_roster") as sr:
            with self.assertRaises(SystemExit):
                hm.cmd_enter(ctx, cat_with(unix_user="guest"), "sess", self.root)
            rh.assert_not_called()
            ex.assert_not_called()
            sp.assert_not_called()
            sr.assert_not_called()
        self.assertEqual(self.spy.calls, [])
        self.assertEqual((self.state / "roster.json").read_text(), before)
        self.assertEqual([p.name for p in self.state.iterdir()], ["roster.json"])


PLAIN = {
    "id": "claude", "kind": "claude", "family": "x", "egress": "local",
    "trust_tool": "claude", "models": [], "resume": ["--resume"],
}


class RosterWins(_Base):
    """A session id on the roster resolves from the roster row: a history hit for the
    same session never supplies the boundary."""

    def _hist(self, **kw):
        """A history row as launch_history returns it — no uid/wall of its own."""
        r = {"name": "loose talk", "title": "loose talk", "session_id": "s1",
             "harness": "claude", "kind": "claude", "cwd": self.root, "source": "history"}
        r.update(kw)
        return r

    def _write(self, rows):
        (self.state / "roster.json").write_text(json.dumps({"schema": 1, "harnesses": rows}))

    def test_enter_by_history_title_uses_the_roster_row(self):
        self._write([self._row(name="sess")])           # the roster name is not the title
        ctx = self._ctx()
        with mock.patch.object(hm, "launch_history", return_value=[self._hist()]), \
             contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, CAT, "loose talk", self.root)
        self.assertTrue(ok)
        self.assertEqual(len(self.spy.calls), 1)
        self.assertEqual(self.spy.calls[0]["name"], "sess")    # the roster's name, not the title
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1")

    def test_enter_by_history_title_still_refuses_a_changed_boundary(self):
        self._write([self._row(name="sess")])
        ctx = self._ctx()
        with mock.patch.object(hm, "launch_history", return_value=[self._hist()]), \
             self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(unix_user="guest"), "loose talk", self.root)
        msg = str(e.exception)
        self.assertIn("sess", msg)
        self.assertIn("/etc/walls/lab.json", msg)
        self.assertEqual(self.spy.calls, [])

    def test_a_picker_target_resolves_the_same_way(self):
        # the picker's target is a registry row — the roster row for its
        # session id still wins before anything is resolved from it
        self._write([self._row(name="sess")])
        ctx = self._ctx()
        target = self._hist()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(unix_user="guest"), "loose talk", self.root, target=target)
        self.assertIn("/etc/walls/lab.json", str(e.exception))
        self.assertEqual(self.spy.calls, [])

    def test_a_session_only_in_history_resumes_as_before(self):
        ctx = self._ctx()
        with mock.patch.object(hm, "launch_history", return_value=[self._hist(session_id="s9")]), \
             contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, cat_with(unix_user="guest"), "loose talk", self.root)
        self.assertTrue(ok)                            # no roster row: no record, no check
        self.assertEqual(len(self.spy.calls), 1)
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s9")

    def test_two_roster_rows_for_one_session_must_agree(self):
        self._write([self._row(name="sess"), self._row(name="other", uid="guest")])
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, CAT, "sess", self.root)
        self.assertIn("different accounts or walls", str(e.exception))
        self.assertEqual(self.spy.calls, [])

    def test_agreeing_rows_for_one_session_resume(self):
        self._write([self._row(name="sess"), self._row(name="dup", cwd=self.root + "/sub")])
        ctx = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, CAT, "sess", self.root)
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1")

    def test_a_history_hit_with_agreeing_roster_rows_uses_the_first(self):
        self._write([self._row(name="sess"), self._row(name="dup", cwd=self.root + "/sub")])
        ctx = self._ctx()
        with mock.patch.object(hm, "launch_history", return_value=[self._hist()]), \
             contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, CAT, "loose talk", self.root)
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["name"], "sess")
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1")


class StrictHarness(_Base):
    """A row with a recorded pair resumes only through its own harness id."""

    def test_a_deleted_harness_refuses(self):
        cat = {"defaults": {}, "lanes": {}, "harness": [PLAIN]}   # "walled" is gone
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat, "sess", self.root, target=self._row())
        msg = str(e.exception)
        self.assertIn("sess", msg)
        self.assertIn("'walled'", msg)
        self.assertIn("may not resume", msg)
        self.assertEqual(self.spy.calls, [])

    def test_a_harness_dropped_from_allow_harness_refuses(self):
        cat = {"defaults": {}, "lanes": {}, "harness": [WALLED, PLAIN],
               "places": {"pad": {"cwd": self.root, "allow_harness": ["claude"]}}}
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat, "sess", self.root, target=self._row())
        msg = str(e.exception)
        self.assertIn("may not resume", msg)
        self.assertIn("place pad", msg)
        self.assertEqual(self.spy.calls, [])

    def test_an_unrecorded_row_still_falls_back_by_kind(self):
        cat = {"defaults": {}, "lanes": {}, "harness": [PLAIN]}   # "walled" is gone
        row = self._row()
        row.pop("uid")
        row.pop("wall")
        ctx = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, cat, "sess", self.root, target=row)
        self.assertTrue(ok)                            # old row: the kind match resumes it
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1")

    def test_escape_sequences_in_the_name_are_cleaned(self):
        cat = {"defaults": {}, "lanes": {}, "harness": [PLAIN]}
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat, "sess", self.root, target=self._row(name="a\x1b[2Jb\x07"))
        msg = str(e.exception)
        self.assertNotIn("\x1b", msg)
        self.assertNotIn("\x07", msg)
        self.assertIn("a[2Jb", msg)
        self.assertIn("may not resume", msg)


class PickerSuppression(_Base):
    """A roster row skipped by the picker still claims its session id: history cannot
    re-offer the same session under another harness."""

    def _hist(self, **kw):
        r = {"name": "loose talk", "title": "loose talk", "session_id": "s1",
             "harness": "claude", "kind": "claude", "cwd": self.root, "source": "history"}
        r.update(kw)
        return r

    def test_a_deleted_harness_suppresses_the_history_row(self):
        cat = {"defaults": {}, "lanes": {}, "harness": [PLAIN]}   # "walled" is gone
        roster = [self._row()]
        reg = hm.build_registry(cat, self.root, [], [], roster, history=[self._hist()],
                                home=Path(self.tmp.name))
        self.assertEqual(reg["cold"], [])
        # the same history row would be offered were the roster row not there
        reg = hm.build_registry(cat, self.root, [], [], [], history=[self._hist()],
                                home=Path(self.tmp.name))
        self.assertEqual([r.get("session_id") for r in reg["cold"]], ["s1"])

    def test_dropped_from_allow_harness_suppresses_the_history_row(self):
        cat = {"defaults": {}, "lanes": {}, "harness": [WALLED, PLAIN],
               "places": {"pad": {"cwd": self.root, "allow_harness": ["claude"]}}}
        scoped = hm.scoped_catalog(cat, hm.place_for(cat, self.root))
        roster = [self._row()]                          # "walled" is not admitted here
        reg = hm.build_registry(scoped, self.root, [], [], roster, history=[self._hist()],
                                home=Path(self.tmp.name))
        self.assertEqual(reg["cold"], [])
        reg = hm.build_registry(scoped, self.root, [], [], [], history=[self._hist()],
                                home=Path(self.tmp.name))
        self.assertEqual([r.get("session_id") for r in reg["cold"]], ["s1"])

    def test_a_live_session_suppresses_the_history_row(self):
        roster = [self._row(pane_id="w1:p9")]
        a = {"pane_id": "w1:p9", "agent": "claude", "cwd": self.root,
             "agent_session": {"value": "s1"}}
        reg = hm.build_registry(CAT, self.root, [a], [{"pane_id": "w1:p9"}], roster,
                                history=[self._hist()], home=Path(self.tmp.name))
        self.assertEqual([r.get("session_id") for r in reg["cold"] if r.get("session_id") == "s1"], [])


class DoorIdentity(_Base):
    """A door wall records the door command's path, so a swap is a changed wall."""

    def _door_cat(self, command):
        return cat_with(wall="door", command=command, drop=("nono_profile",))

    def test_the_same_door_resumes(self):
        row = self._row(wall="door:/doors/a")
        ctx = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, self._door_cat("/doors/a"), "sess", self.root, target=row)
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1")

    def test_a_swapped_door_refuses(self):
        row = self._row(wall="door:/doors/a")
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, self._door_cat("/doors/b"), "sess", self.root, target=row)
        msg = str(e.exception)
        self.assertIn("behind the door '/doors/a'", msg)
        self.assertIn("behind the door '/doors/b'", msg)
        self.assertEqual(self.spy.calls, [])

    def test_a_door_for_a_profile_refuses(self):
        row = self._row(wall="door:/doors/a")
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, CAT, "sess", self.root, target=row)   # back to a nono_profile
        msg = str(e.exception)
        self.assertIn("behind the door '/doors/a'", msg)
        self.assertIn("/etc/walls/lab.json", msg)


if __name__ == "__main__":
    unittest.main()
