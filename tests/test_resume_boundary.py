"""The resume boundary: boundaries.json maps a session id to the harness,
account (`uid`) and wall the session launched under. cmd_enter looks the
target's session up in the ledger and refuses when the catalog now resolves
differently — the record belongs to the session, so rebound, unbound,
adopted, renamed and merged rows cannot lose it. Account lookups and the
launch seams are stubbed — no privileges are dropped for real.
"""
import contextlib
import io
import json
import os
import stat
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

PLAIN = {
    "id": "claude", "kind": "claude", "family": "x", "egress": "local",
    "trust_tool": "claude", "models": [], "resume": ["--resume"],
}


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
    """The launch seam, spied: start() records the harness and returns a pane."""

    def __init__(self):
        self.calls = []

    def start(self, cat, h, name, root, ctx, *args, **kw):
        self.calls.append({"h": h, "name": name, "root": root, "args": args, "kw": kw})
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
             "session_id": "s1", "pane_id": ""}
        r.update(kw)
        return r

    def _bound(self, **kw):
        b = {"harness": "walled", "uid": "lab", "wall": "/etc/walls/lab.json"}
        b.update(kw)
        return b

    def _ledger(self, sessions):
        (self.state / "boundaries.json").write_text(
            json.dumps({"schema": 1, "sessions": sessions}))

    def _write(self, rows):
        (self.state / "roster.json").write_text(json.dumps({"schema": 1, "harnesses": rows}))

    def _hist(self, **kw):
        """A history row as launch_history returns it."""
        r = {"name": "loose talk", "title": "loose talk", "session_id": "s1",
             "harness": "claude", "kind": "claude", "cwd": self.root, "source": "history"}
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


class LedgerFile(_Base):
    """boundaries.json: born 0600, missing is empty, unreadable refuses a resume."""

    def test_a_missing_file_is_no_records(self):
        self.assertEqual(hm.load_boundaries(), {"schema": hm.SCHEMA, "sessions": {}})
        self.assertIsNone(hm.boundary_record("s1"))

    def test_record_boundary_writes_the_shape(self):
        hm.record_boundary("s1", self._bound())
        data = json.loads((self.state / "boundaries.json").read_text())
        self.assertEqual(data, {"schema": hm.SCHEMA, "sessions": {"s1": self._bound()}})

    def test_the_file_is_0600(self):
        hm.record_boundary("s1", self._bound())
        mode = stat.S_IMODE((self.state / "boundaries.json").stat().st_mode)
        self.assertEqual(mode, 0o600)

    def test_an_unreadable_ledger_refuses_the_resume(self):
        self._write([self._row()])
        (self.state / "boundaries.json").write_text("{not json")
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, CAT, "sess", self.root)
        self.assertIn("boundaries.json", str(e.exception))
        self.assertEqual(self.spy.calls, [])


class LedgerKeeping(unittest.TestCase):
    REC = {"harness": "walled", "uid": "lab", "wall": "/p.json"}

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        env = mock.patch.dict(os.environ, {"COWBELL_STATE_DIR": d.name})
        env.start()
        self.addCleanup(env.stop)
        self.state = Path(d.name)

    def test_renaming_a_harness_carries_its_records(self):
        hm.record_boundary("s1", self.REC)
        hm.save_roster([{"name": "a", "harness": "walled", "pending_boundary": dict(self.REC)}])
        hm.rename_harness_refs("walled", "lab-claude")
        self.assertEqual(hm.boundary_record("s1"), {**self.REC, "harness": "lab-claude"})
        self.assertEqual(hm.load_roster()[0]["pending_boundary"]["harness"], "lab-claude")

    def test_another_kind_in_the_pane_does_not_take_the_record(self):
        row = {"pane_id": "w:1", "session_id": "", "kind": "codex", "pending_boundary": dict(self.REC)}
        hm.bind_sitting(row, {"pane_id": "w:1", "session_id": "c1", "kind": "claude"})
        self.assertIsNone(hm.boundary_record("c1"))

    def test_a_kind_seen_before_its_id_does_not_take_the_record(self):
        row = {"pane_id": "w:1", "session_id": "", "kind": "codex",
               "pending_boundary": {**self.REC, "kind": "codex"}}
        hm.bind_sitting(row, {"pane_id": "w:1", "kind": "claude"})
        hm.bind_sitting(row, {"pane_id": "w:1", "kind": "claude", "session_id": "c1"})
        self.assertIsNone(hm.boundary_record("c1"))

    def test_adopting_before_the_id_is_known_keeps_the_record_waiting(self):
        hm.save_roster([{"name": "audit", "cwd": str(self.state), "kind": "claude", "harness": "walled",
                         "pane_id": "w:1", "session_id": "",
                         "pending_boundary": {**self.REC, "kind": "claude"}}])
        live = {"pane_id": "w:1", "agent": "claude", "cwd": str(self.state)}
        with mock.patch.object(hm, "live_agent_to_adopt", return_value=live), \
                mock.patch.object(hm, "report_identity"), contextlib.redirect_stdout(io.StringIO()):
            row = hm.cmd_adopt(hm.Ctx(cwd=str(self.state), live=hm.LiveSource()), {"harness": []})
        self.assertEqual(row["harness"], "walled")
        hm.bind_sitting(row, {"pane_id": "w:1", "kind": "claude", "session_id": "s1"})
        self.assertEqual(hm.boundary_record("s1"), self.REC)

    def test_a_bad_ledger_stops_a_harness_rename_before_the_catalog_changes(self):
        hm.boundaries_path().write_text("[]")
        with mock.patch.object(hm, "ask", return_value="lab"), \
                mock.patch.object(hm, "harness_set_field") as wrote, self.assertRaises(SystemExit):
            hm._rename_harness("walled")
        wrote.assert_not_called()

    def test_another_session_does_not_reclaim_a_row_still_waiting_for_its_id(self):
        row = {"name": "audit", "cwd": "/w", "kind": "claude", "harness": "walled", "pane_id": "w:1",
               "session_id": "", "pending_boundary": dict(self.REC)}
        rows = [row]
        live = {"name": "claude", "cwd": "/w", "harness": "claude", "kind": "claude",
                "session_id": "other", "pane_id": "w:2"}
        hm.remember_live({"live": [live]}, rows)
        self.assertEqual(row["pending_boundary"], self.REC)
        self.assertEqual(row["session_id"], "")

    def test_a_dangling_symlink_refuses(self):
        hm.boundaries_path().symlink_to(self.state / "gone.json")
        with self.assertRaises(SystemExit):
            hm.boundary_record("s1")

    def test_a_newer_ledger_refuses_before_anything_starts(self):
        hm.boundaries_path().write_text(json.dumps({"schema": hm.SCHEMA + 1, "sessions": {}}))
        h = {"id": "x", "kind": "claude", "command": sys.executable}
        with mock.patch.object(hm.subprocess, "Popen") as popen, self.assertRaisesRegex(SystemExit, "is schema"):
            hm.spawn_here({"harness": [h]}, h, "n", os.path.realpath(self.state), hm.Ctx(cwd=str(self.state), live=hm.LiveSource()))
        popen.assert_not_called()

    def test_concurrent_writers_lose_nothing(self):
        import subprocess
        code = ("import sys, cowbell as hm\n"
                "for i in range(10): hm.record_boundary(f'{sys.argv[1]}-{i}', {'harness': 'x'})\n")
        root = str(Path(__file__).resolve().parent.parent)
        ps = [subprocess.Popen([sys.executable, "-c", code, n], cwd=root) for n in "abc"]
        self.assertEqual([p.wait() for p in ps], [0, 0, 0])
        self.assertEqual(len(hm.load_boundaries()["sessions"]), 30)


class LedgerShape(unittest.TestCase):
    def test_a_file_that_parses_but_is_no_ledger_refuses(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"COWBELL_STATE_DIR": d}):
            for text in ("[]", "{}", '{"sessions": []}', '{"sessions": {"s1": null}}', '{"sessions": {"s1": "x"}}'):
                hm.boundaries_path().write_text(text)
                with self.subTest(text=text), self.assertRaises(SystemExit):
                    hm.boundary_record("s1")

    def test_a_pending_boundary_does_not_follow_its_row_to_another_pane(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"COWBELL_STATE_DIR": d}):
            row = {"pane_id": "w:1", "session_id": "",
                   "pending_boundary": {"harness": "walled", "uid": "lab", "wall": "/p.json"}}
            hm.bind_sitting(row, {"pane_id": "w:2"})
            hm.bind_sitting(row, {"pane_id": "w:2", "session_id": "other"})
            self.assertIsNone(hm.boundary_record("other"))


class BoundaryRecord(_Base):
    """Only launches cowbell made write the ledger, under the session id."""

    def _confine_stubs(self):
        pw = mock.Mock(pw_uid=4242, pw_dir="/nonexistent-home", pw_name="lab")
        which = {"agent-run": "/usr/local/bin/agent-run", "nono": "/usr/bin/nono"}
        return (mock.patch("pwd.getpwnam", return_value=pw),
                mock.patch.object(hm.os, "geteuid", return_value=0),
                mock.patch.object(hm.shutil, "which", side_effect=lambda n: which.get(n)),
                mock.patch.object(hm, "_wall_file_problem", return_value=""))

    def test_record_here(self):
        hm._record_here(WALLED, "sess", self.root, "", "", "", "", None, "s1",
                        ["agent-run", "lab", "--", "claude"], "w1:p1", cat=CAT)
        row = hm.load_roster()[-1]
        self.assertNotIn("uid", row)
        self.assertNotIn("wall", row)
        self.assertEqual(hm.boundary_record("s1"), self._bound())

    def test_record_here_with_no_session_id_records_nothing(self):
        hm._record_here(WALLED, "sess", self.root, "", "", "", "", None, "",
                        ["agent-run", "lab", "--", "claude"], None, cat=CAT)
        self.assertEqual(hm.load_boundaries()["sessions"], {})

    def test_spawn_here(self):
        captured = {}

        def fake_popen(argv, **kw):
            captured["argv"] = argv
            proc = mock.Mock()
            proc.pid = 5150
            return proc

        which = {"agent-run": "/usr/local/bin/agent-run", "nono": "/usr/bin/nono"}
        h = {**WALLED, "session_id_flag": "--session-id"}
        cat = {**CAT, "harness": [h]}
        with mock.patch("pwd.getpwnam", return_value=mock.Mock(pw_uid=4242)), \
             mock.patch.object(hm.os, "geteuid", return_value=0), \
             mock.patch.object(hm.shutil, "which", side_effect=lambda n: which.get(n)), \
             mock.patch.object(hm, "_wall_file_problem", return_value=""), \
             mock.patch.object(hm.subprocess, "Popen", side_effect=fake_popen):
            hm.spawn_here(cat, h, "sess", self.root, hm.Ctx(cwd=self.root))
        self.assertEqual(captured["argv"][0], "/usr/local/bin/agent-run")
        sessions = hm.load_boundaries()["sessions"]
        self.assertEqual(len(sessions), 1)
        sid, rec = next(iter(sessions.items()))
        self.assertEqual(rec, self._bound())
        row = hm.load_roster()[-1]
        self.assertEqual(row["session_id"], sid)
        self.assertNotIn("uid", row)

    def test_raise_harness_with_a_known_id_records(self):
        """A native start returns the session id: the ledger gets it at once."""
        res = {"agent": {"agent_session": {"value": "s1"}}}
        with mock.patch.object(hm, "wait_shell"), \
             mock.patch.object(hm, "create_tab",
                               return_value={"pane_id": "w1:p1", "tab_id": "w1:t1", "workspace_id": "w1"}), \
             mock.patch.object(hm, "project_workspace", return_value=None), \
             mock.patch.object(hm, "pick_workspace", return_value="w1"), \
             mock.patch.object(hm, "herdr", return_value=res), \
             mock.patch.object(hm, "report_identity"), \
             mock.patch.object(hm, "mark_harness"):
            hm.raise_harness(CAT, PLAIN, "sess", self.root, hm.Ctx(cwd=self.root))
        self.assertEqual(hm.boundary_record("s1"),
                         {"harness": "claude", "uid": "", "wall": ""})
        row = hm.load_roster()[-1]
        self.assertNotIn("pending_boundary", row)
        self.assertNotIn("uid", row)

    def _raise_pending(self):
        """A pane-run launch: the session id is not known when the row is written."""
        pw = mock.Mock(pw_uid=4242, pw_dir="/nonexistent-home", pw_name="lab")
        which = {"agent-run": "/usr/local/bin/agent-run", "nono": "/usr/bin/nono"}
        with mock.patch("pwd.getpwnam", return_value=pw), \
             mock.patch.object(hm.os, "geteuid", return_value=0), \
             mock.patch.object(hm.shutil, "which", side_effect=lambda n: which.get(n)), \
             mock.patch.object(hm, "_wall_file_problem", return_value=""), \
             mock.patch.object(hm, "wait_shell"), \
             mock.patch.object(hm, "create_tab",
                               return_value={"pane_id": "w1:p1", "tab_id": "w1:t1", "workspace_id": "w1"}), \
             mock.patch.object(hm, "project_workspace", return_value=None), \
             mock.patch.object(hm, "pick_workspace", return_value="w1"), \
             mock.patch.object(hm, "herdr", return_value={}), \
             mock.patch.object(hm, "report_identity"), \
             mock.patch.object(hm, "mark_harness"):
            hm.raise_harness(CAT, WALLED, "sess", self.root, hm.Ctx(cwd=self.root))

    def test_raise_harness_without_an_id_leaves_pending_boundary(self):
        self._raise_pending()
        row = hm.load_roster()[-1]
        self.assertEqual(row["pending_boundary"],
                         {"harness": "walled", "kind": "claude", "uid": "lab", "wall": "/etc/walls/lab.json"})
        self.assertEqual(hm.load_boundaries()["sessions"], {})

    def test_the_first_session_id_in_the_same_pane_files_the_record(self):
        self._raise_pending()
        a = {"pane_id": "w1:p1", "agent": "claude", "cwd": self.root,
             "agent_session": {"value": "s1"}}
        rows = hm.load_roster()
        hm.refresh_sessions(rows, agents=[a])
        self.assertEqual(hm.boundary_record("s1"), self._bound())
        row = hm.load_roster()[-1]
        self.assertEqual(row["session_id"], "s1")
        self.assertNotIn("pending_boundary", row)

    def test_a_bind_to_a_different_pane_drops_pending_unrecorded(self):
        self._raise_pending()
        rows = hm.load_roster()
        row = rows[0]
        row["pane_id"] = ""                       # the launch pane is gone
        hm.bind_sitting(row, {"session_id": "s9", "kind": "claude", "cwd": self.root,
                              "pane_id": "w1:p7"})
        self.assertNotIn("pending_boundary", row)
        self.assertIsNone(hm.boundary_record("s9"))

    def test_unbind_drops_pending_unrecorded(self):
        self._raise_pending()
        rows = hm.load_roster()
        hm.unbind_sitting(rows[0])
        self.assertNotIn("pending_boundary", rows[0])
        self.assertEqual(hm.load_boundaries()["sessions"], {})

    def test_late_id_then_the_catalog_loses_the_wall(self):
        """End to end: launch, id arrives, wall removed — the resume refuses."""
        self._raise_pending()
        a = {"pane_id": "w1:p1", "agent": "claude", "cwd": self.root,
             "agent_session": {"value": "s1"}}
        hm.refresh_sessions(hm.load_roster(), agents=[a])
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(drop=("nono_profile",)), "sess", self.root)
        self.assertIn("/etc/walls/lab.json", str(e.exception))
        self.assertEqual(self.spy.calls, [])

    def test_cmd_adopt_writes_nothing_and_the_sessions_record_still_rules(self):
        self._ledger({"s9": self._bound()})
        self._write([self._row(name="old", session_id="s9", pane_id="w1:p9")])
        a = {"pane_id": "w1:p9", "agent": "claude", "cwd": self.root, "tab_id": "w1:t1",
             "agent_session": {"value": "s9"}, "terminal_title_stripped": "claude"}
        live = _Live(agents=[a], snap={"agents": [a], "tabs": [{"tab_id": "w1:t1", "label": "sess"}]})
        ctx = hm.Ctx(cwd=self.root, mode="here", live=live)
        with mock.patch.object(hm, "report_identity"), contextlib.redirect_stdout(io.StringIO()):
            out = hm.cmd_adopt(ctx, CAT, name="sess")
        self.assertNotIn("uid", out)
        self.assertNotIn("wall", out)
        # the adopted row names the kind, not the harness — the ledger still says walled
        self.assertEqual(out["harness"], "claude")
        ctx2 = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx2, CAT, out["name"], self.root)
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["h"]["id"], "walled")
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s9")

    def test_adopt_in_another_pane_resumes_walled_too(self):
        self._ledger({"s9": self._bound()})
        self._write([self._row(name="old", session_id="s9", pane_id="w1:p3")])
        a = {"pane_id": "w1:p9", "agent": "claude", "cwd": self.root, "tab_id": "w1:t1",
             "agent_session": {"value": "s9"}, "terminal_title_stripped": "claude"}
        live = _Live(agents=[a], snap={"agents": [a], "tabs": [{"tab_id": "w1:t1", "label": "sess"}]})
        ctx = hm.Ctx(cwd=self.root, mode="here", live=live)
        with mock.patch.object(hm, "report_identity"), contextlib.redirect_stdout(io.StringIO()):
            out = hm.cmd_adopt(ctx, CAT, pane_id="w1:p9")
        ctx2 = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx2, CAT, out["name"], self.root)
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["h"]["id"], "walled")

    def test_remember_live_writes_nothing(self):
        a = {"pane_id": "w1:p9", "agent": "claude", "cwd": self.root, "tab_id": "w1:t1",
             "agent_status": "idle", "agent_session": {"value": "s9"},
             "terminal_title_stripped": "claude"}
        reg = hm.build_registry(CAT, self.root, [a], [], [], home=Path(self.tmp.name))
        rows = []
        hm.remember_live(reg, rows)
        self.assertEqual(len(rows), 1)
        self.assertNotIn("uid", rows[0])
        self.assertNotIn("wall", rows[0])
        self.assertEqual(hm.load_boundaries()["sessions"], {})

    def test_remember_live_rebind_keeps_the_sessions_record(self):
        """A cold row reclaimed for the session it already names: the ledger decides."""
        self._ledger({"s9": self._bound()})
        reg = {"live": [{"name": "seen", "harness": "claude", "kind": "claude", "cwd": self.root,
                         "pane_id": "w1:p9", "session_id": "s9", "on_roster": False}]}
        rows = [self._row(name="old", session_id="s9", pane_id="w1:p3", harness="claude")]
        with mock.patch.object(hm, "save_roster"):
            hm.remember_live(reg, rows)
        self.assertEqual(len(rows), 1)
        self.assertNotIn("uid", rows[0])
        self.assertEqual(hm.boundary_record("s9"), self._bound())

    def test_pin_session_name_writes_nothing(self):
        target = {"session_id": "s-hist", "cwd": self.root, "harness": "walled", "kind": "claude"}
        with mock.patch.object(hm, "report_identity"), contextlib.redirect_stdout(io.StringIO()):
            hm.pin_session_name("old-name", "new-name", target=target)
        row = hm.load_roster()[-1]
        self.assertEqual(row["source"], "rename")
        self.assertNotIn("uid", row)
        self.assertNotIn("wall", row)
        self.assertEqual(hm.load_boundaries()["sessions"], {})

    def test_a_rename_does_not_move_the_record(self):
        self._write([self._row()])
        self._ledger({"s1": self._bound()})
        with mock.patch.object(hm, "report_identity"), contextlib.redirect_stdout(io.StringIO()):
            hm.pin_session_name("sess", "renamed")
        self.assertEqual(hm.boundary_record("s1"), self._bound())
        ctx = self._ctx()
        with self.assertRaises(SystemExit):
            hm.cmd_enter(ctx, cat_with(drop=("nono_profile",)), "renamed", self.root)
        self.assertEqual(self.spy.calls, [])


class ResumeBoundary(_Base):
    """cmd_enter refuses a dormant resume whose recorded boundary differs."""

    def test_unchanged_resumes(self):
        self._ledger({"s1": self._bound()})
        ctx = self._ctx()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok = hm.cmd_enter(ctx, CAT, "sess", self.root, target=self._row())
        self.assertTrue(ok)
        self.assertEqual(len(self.spy.calls), 1)
        self.assertEqual(self.spy.calls[0]["h"]["id"], "walled")
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1")
        self.assertIn("resumed sess", out.getvalue())

    def test_account_changed_refuses(self):
        self._ledger({"s1": self._bound()})
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(unix_user="guest"), "sess", self.root, target=self._row())
        msg = str(e.exception)
        self.assertIn("'lab'", msg)
        self.assertIn("'guest'", msg)
        self.assertIn("/etc/walls/lab.json", msg)
        self.assertIn("start a new session", msg)
        self.assertEqual(self.spy.calls, [])

    def test_wall_changed_refuses(self):
        self._ledger({"s1": self._bound()})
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
        self._ledger({"s1": self._bound()})
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(drop=("nono_profile",)), "sess", self.root, target=self._row())
        msg = str(e.exception)
        self.assertIn("/etc/walls/lab.json", msg)
        self.assertIn("with no wall", msg)
        self.assertEqual(self.spy.calls, [])

    def test_wall_added_refuses(self):
        self._ledger({"s1": self._bound(uid="", wall="")})
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, CAT, "sess", self.root, target=self._row(harness="claude"))
        msg = str(e.exception)
        self.assertIn("with no wall", msg)
        self.assertIn("/etc/walls/lab.json", msg)
        self.assertEqual(self.spy.calls, [])

    def test_no_record_resumes_as_before(self):
        ctx = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, cat_with(unix_user="guest"), "sess", self.root, target=self._row())
        self.assertTrue(ok)                            # no ledger entry: no check at all
        self.assertEqual(len(self.spy.calls), 1)

    def test_control_characters_in_the_recorded_value(self):
        self._ledger({"s1": self._bound(uid="la\x1b[2Jb", wall="w\x00all")})
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, CAT, "sess", self.root, target=self._row())
        msg = str(e.exception)
        self.assertNotIn("\x1b", msg)
        self.assertNotIn("\x00", msg)
        self.assertIn("'la[2Jb'", msg)                 # cleaned, repr'd
        self.assertIn("'wall'", msg)
        self.assertEqual(self.spy.calls, [])

    def test_a_broken_catalog_surfaces_its_own_refusal(self):
        self._ledger({"s1": self._bound()})
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(wall="bogus"), "sess", self.root, target=self._row())
        self.assertIn('the only value is "door"', str(e.exception))

    def test_the_check_fires_before_the_sheet_opens(self):
        self._ledger({"s1": self._bound()})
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
        self._ledger({"s1": self._bound()})
        live = _Live(agents=[{"pane_id": "w1:p9", "name": "sess", "agent": "claude", "cwd": self.root}])
        ctx = self._ctx(live)
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, cat_with(unix_user="guest"), "sess", self.root, target=self._row())
        self.assertTrue(ok)                            # attaching is not a resume
        self.assertEqual([a.get("pane_id") for a in live.focused], ["w1:p9"])
        self.assertEqual(self.spy.calls, [])

    def test_a_still_present_pane_is_still_a_resume(self):
        self._ledger({"s1": self._bound()})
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
        self._write([self._row()])
        self._ledger({"s1": self._bound()})
        roster_before = (self.state / "roster.json").read_text()
        ledger_before = (self.state / "boundaries.json").read_text()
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
        self.assertEqual((self.state / "roster.json").read_text(), roster_before)
        self.assertEqual((self.state / "boundaries.json").read_text(), ledger_before)
        self.assertEqual(sorted(p.name for p in self.state.iterdir()),
                         ["boundaries.json", "roster.json"])


class UnchangedCatalog(_Base):
    """An unchanged catalog always resumes — wherever the boundary was set."""

    def _resumes(self, cat, rec, **rowkw):
        self._ledger({"s1": rec})
        ctx = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, cat, "sess", self.root,
                              target=self._row(harness=rec["harness"], **rowkw))
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["h"]["id"], rec["harness"])
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1")

    def test_harness_level(self):
        self._resumes(CAT, self._bound())

    def test_place_level(self):
        cat = {"defaults": {}, "lanes": {}, "harness": [PLAIN],
               "places": {"lab": {"cwd": self.root, "unix_user": "p", "nono_profile": "/p.json"}}}
        self._resumes(cat, {"harness": "claude", "uid": "p", "wall": "/p.json"})

    def test_defaults_level(self):
        cat = {"defaults": {"unix_user": "d", "nono_profile": "/d.json"},
               "lanes": {}, "harness": [PLAIN]}
        self._resumes(cat, {"harness": "claude", "uid": "d", "wall": "/d.json"})

    def test_no_account(self):
        cat = {"defaults": {}, "lanes": {}, "harness": [PLAIN]}
        self._resumes(cat, {"harness": "claude", "uid": "", "wall": ""})

    def test_symlinked_door(self):
        real = os.path.join(self.root, "real-door")
        link = os.path.join(self.root, "link-door")
        os.symlink(real, link)                         # target need not exist for realpath
        h = {**WALLED, "wall": "door", "command": link}
        h.pop("nono_profile")
        cat = cat_with(wall="door", command=link, drop=("nono_profile",))
        self._resumes(cat, self._bound(wall=f"door:{os.path.realpath(real)}"), cwd=self.root)


class StrictHarness(_Base):
    """A session with a ledger record resumes only through the record's harness id."""

    def test_a_deleted_harness_refuses(self):
        self._ledger({"s1": self._bound()})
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
        self._ledger({"s1": self._bound()})
        cat = {"defaults": {}, "lanes": {}, "harness": [WALLED, PLAIN],
               "places": {"pad": {"cwd": self.root, "allow_harness": ["claude"]}}}
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat, "sess", self.root, target=self._row())
        msg = str(e.exception)
        self.assertIn("may not resume", msg)
        self.assertIn("place pad", msg)
        self.assertEqual(self.spy.calls, [])

    def test_the_record_wins_over_the_rows_harness(self):
        """An adopted/renamed row saying another id still resumes as the record's."""
        self._ledger({"s1": self._bound()})
        cat = {"defaults": {}, "lanes": {}, "harness": [WALLED, PLAIN]}
        ctx = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, cat, "sess", self.root,
                              target=self._row(harness="claude"))   # row lies: record wins
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["h"]["id"], "walled")

    def test_an_unrecorded_row_still_falls_back_by_kind(self):
        cat = {"defaults": {}, "lanes": {}, "harness": [PLAIN]}   # "walled" is gone
        ctx = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, cat, "sess", self.root, target=self._row())
        self.assertTrue(ok)                            # no record: the kind match resumes it
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1")

    def test_escape_sequences_in_the_name_are_cleaned(self):
        self._ledger({"s1": self._bound()})
        cat = {"defaults": {}, "lanes": {}, "harness": [PLAIN]}
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat, "sess", self.root, target=self._row(name="a\x1b[2Jb\x07"))
        msg = str(e.exception)
        self.assertNotIn("\x1b", msg)
        self.assertNotIn("\x07", msg)
        self.assertIn("a[2Jb", msg)
        self.assertIn("may not resume", msg)


class ResumeRoutes(_Base):
    """Every route to a recorded session resumes walled or refuses — never unwalled."""

    def test_by_id_prefix(self):
        self._write([self._row(session_id="s1abcdef")])
        self._ledger({"s1abcdef": self._bound()})
        ctx = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, CAT, "s1", self.root)
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["h"]["id"], "walled")
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1abcdef")

    def test_a_numeric_id(self):
        self._write([self._row(session_id=12345)])
        self._ledger({"12345": self._bound()})
        ctx = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, CAT, "sess", self.root)
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["h"]["id"], "walled")

    def test_by_history_title(self):
        self._write([self._row(name="sess")])
        self._ledger({"s1": self._bound()})
        ctx = self._ctx()
        with mock.patch.object(hm, "launch_history", return_value=[self._hist()]), \
             contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, CAT, "loose talk", self.root)
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["h"]["id"], "walled")
        self.assertEqual(self.spy.calls[0]["name"], "sess")    # the roster's name, not the title
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1")

    def test_by_history_title_still_refuses_a_changed_boundary(self):
        self._write([self._row(name="sess")])
        self._ledger({"s1": self._bound()})
        ctx = self._ctx()
        with mock.patch.object(hm, "launch_history", return_value=[self._hist()]), \
             self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(unix_user="guest"), "loose talk", self.root)
        msg = str(e.exception)
        self.assertIn("sess", msg)
        self.assertIn("/etc/walls/lab.json", msg)
        self.assertEqual(self.spy.calls, [])

    def test_a_picker_target_resolves_the_same_way(self):
        self._write([self._row(name="sess")])
        self._ledger({"s1": self._bound()})
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(unix_user="guest"), "loose talk", self.root,
                         target=self._hist())
        self.assertIn("/etc/walls/lab.json", str(e.exception))
        self.assertEqual(self.spy.calls, [])

    def test_a_session_only_in_history_uses_its_record(self):
        """History row claiming another harness: the record's id still runs."""
        self._ledger({"s9": self._bound()})
        ctx = self._ctx()
        hist = self._hist(session_id="s9", harness="claude")
        with mock.patch.object(hm, "launch_history", return_value=[hist]), \
             contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, {**CAT, "harness": [WALLED, PLAIN]}, "loose talk", self.root)
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["h"]["id"], "walled")
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s9")

    def test_a_session_only_in_history_with_no_record_resumes_as_before(self):
        ctx = self._ctx()
        with mock.patch.object(hm, "launch_history", return_value=[self._hist(session_id="s9")]), \
             contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, cat_with(unix_user="guest"), "loose talk", self.root)
        self.assertTrue(ok)                            # no record: no check
        self.assertEqual(len(self.spy.calls), 1)
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s9")

    def test_the_pane_taken_by_another_session_same_folder(self):
        """s1's row is rebound to s2 in its pane; s1 resumed from history still refuses."""
        self._write([self._row(name="sess", session_id="s1", pane_id="w1:p1")])
        self._ledger({"s1": self._bound()})
        a = {"pane_id": "w1:p1", "agent": "claude", "cwd": self.root,
             "agent_session": {"value": "s2"}}
        hm.refresh_sessions(hm.load_roster(), agents=[a])
        self.assertEqual(hm.load_roster()[0]["session_id"], "s2")   # the pane moved on
        ctx = self._ctx()
        with mock.patch.object(hm, "launch_history", return_value=[self._hist()]), \
             self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(drop=("nono_profile",)), "loose talk", self.root)
        self.assertIn("/etc/walls/lab.json", str(e.exception))
        self.assertEqual(self.spy.calls, [])
        # unchanged catalog: the same history row resumes walled
        ctx = self._ctx()
        with mock.patch.object(hm, "launch_history", return_value=[self._hist()]), \
             contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, CAT, "loose talk", self.root)
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["h"]["id"], "walled")

    def test_the_pane_taken_by_another_project(self):
        """s1's row is unbound when the pane moves away; s1 from history still refuses."""
        self._write([self._row(name="sess", session_id="s1", pane_id="w1:p1")])
        self._ledger({"s1": self._bound()})
        other = tempfile.mkdtemp(dir=os.path.dirname(self.root))  # another tree entirely
        a = {"pane_id": "w1:p1", "agent": "claude", "cwd": other,
             "agent_session": {"value": "s2"}}
        hm.refresh_sessions(hm.load_roster(), agents=[a])
        self.assertEqual(hm.load_roster()[0]["session_id"], "")     # unbound entirely
        ctx = self._ctx()
        with mock.patch.object(hm, "launch_history", return_value=[self._hist()]), \
             self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, cat_with(drop=("nono_profile",)), "loose talk", self.root)
        self.assertIn("/etc/walls/lab.json", str(e.exception))
        self.assertEqual(self.spy.calls, [])
        ctx = self._ctx()
        with mock.patch.object(hm, "launch_history", return_value=[self._hist()]), \
             contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, CAT, "loose talk", self.root)
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["h"]["id"], "walled")

    def test_two_roster_rows_for_one_session_share_the_record(self):
        """Merged/duplicated rows are harmless now: the session has one record."""
        self._write([self._row(name="sess"), self._row(name="dup", cwd=self.root + "/sub")])
        self._ledger({"s1": self._bound()})
        ctx = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, CAT, "sess", self.root)
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1")


class DoorIdentity(_Base):
    """A door wall records the door command's path, so a swap is a changed wall."""

    def _door_cat(self, command):
        return cat_with(wall="door", command=command, drop=("nono_profile",))

    def test_the_same_door_resumes(self):
        self._ledger({"s1": self._bound(wall="door:/doors/a")})
        ctx = self._ctx()
        with contextlib.redirect_stdout(io.StringIO()):
            ok = hm.cmd_enter(ctx, self._door_cat("/doors/a"), "sess", self.root, target=self._row())
        self.assertTrue(ok)
        self.assertEqual(self.spy.calls[0]["kw"].get("resume_id"), "s1")

    def test_a_swapped_door_refuses(self):
        self._ledger({"s1": self._bound(wall="door:/doors/a")})
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, self._door_cat("/doors/b"), "sess", self.root, target=self._row())
        msg = str(e.exception)
        self.assertIn("behind the door '/doors/a'", msg)
        self.assertIn("behind the door '/doors/b'", msg)
        self.assertEqual(self.spy.calls, [])

    def test_a_door_for_a_profile_refuses(self):
        self._ledger({"s1": self._bound(wall="door:/doors/a")})
        ctx = self._ctx()
        with self.assertRaises(SystemExit) as e:
            hm.cmd_enter(ctx, CAT, "sess", self.root, target=self._row())   # back to a nono_profile
        msg = str(e.exception)
        self.assertIn("behind the door '/doors/a'", msg)
        self.assertIn("/etc/walls/lab.json", msg)


class PickerSuppression(_Base):
    """A roster row skipped by the picker still claims its session id: history cannot
    re-offer the same session under another harness."""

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


if __name__ == "__main__":
    unittest.main()
