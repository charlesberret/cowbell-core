"""New Session rows say which unix account the sitting would run as.

Every feature test pins a per-harness resolution: the cats give `walled` its
own `unix_user`, so swapping `confine_target(cat, root, h)` back for the
old folder-wide value (the place's, else [defaults]') fails them. The
byte-identical test is the opposite guard: with no account anywhere, a start
row must read exactly as it did before.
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
os.environ.setdefault("COWBELL_GLYPHS", "lobe")
import cowbell as hm  # noqa: E402

ROOT = os.path.realpath(tempfile.mkdtemp())


def _h(hid, **kw):
    """A catalog harness row. `command` marks it a wrapper so nothing launches."""
    return {"id": hid, "kind": "pi", "title": f"{hid} runner", "family": "oll",
            "egress": "vendor", "trust_tool": hid, "models": [],
            "command": f"/nonexistent/{hid}", **kw}


def _cat(harnesses, defaults=None, places=None):
    cat = {"defaults": defaults or {}, "harness": list(harnesses)}
    if places:
        cat["places"] = places
    return cat


def _startable(hid, title=None):
    return {"harness": hid, "kind": "pi", "title": title or f"{hid} runner",
            "installed": True, "trust": {"verdict": "ok"}}


def _reg(*startable):
    return {"root": ROOT, "subject": "", "live": [], "cold": [],
            "startable": list(startable), "absent": []}


def line(reg, hid, **kw):
    choices = hm.picker_choices(reg, [], **kw)
    row = next(c for c in choices if c["section"] == "start" and c["target"]["harness"] == hid)
    return hm.ANSI_RE.sub("", row["line"])


def drawn(reg, hid, width, **kw):
    choices = hm.picker_choices(reg, [], width=width, **kw)
    text = hm.render_picker(reg, choices, width=width)
    start = next(c for c in choices if c["section"] == "start")
    row = text.splitlines()[start["row"]]
    return row, hm.ANSI_RE.sub("", row)


GUEST = {"cwd": ROOT, "unix_user": "guest"}


def at(cat, place=GUEST):
    """picker_choices kwargs for this catalog with `place` as its one place, opened from ROOT."""
    return {"cat": {**cat, "places": {"here": place}}, "root": ROOT}


_REFUSED = hm._account_refused


def setUpModule():
    """The layout tests name accounts no host has: answer the account check for them.
    RefusedAccount asks the real one."""
    global _ACCOUNTS, _STATE, _ENV
    _ACCOUNTS = mock.patch.object(hm, "_account_refused", return_value=False)
    _ACCOUNTS.start()
    _STATE = tempfile.TemporaryDirectory()
    _ENV = mock.patch.dict(os.environ, {"XDG_STATE_HOME": _STATE.name, "XDG_CONFIG_HOME": _STATE.name})
    _ENV.start()


def tearDownModule():
    _ENV.stop()
    _STATE.cleanup()
    _ACCOUNTS.stop()


class RefusedAccount(unittest.TestCase):
    """A row never names an account the launch would refuse."""

    def row(self, **kw):
        cat = _cat([_h("pi", **kw)])
        with mock.patch.object(hm, "_account_refused", _REFUSED):
            return line(_reg(_startable("pi")), "pi", cat=cat, root=ROOT)

    def test_another_account_with_no_wall(self):
        self.assertIn("launch would be refused", self.row(unix_user="nobody"))

    def test_an_account_this_host_does_not_have(self):
        self.assertIn("launch would be refused", self.row(unix_user="no-such-account", nono_profile="/p.json"))

    def test_another_account_with_a_wall_is_named(self):
        self.assertIn("runs as nobody", self.row(unix_user="nobody", nono_profile="/p.json"))


class StartRowAccount(unittest.TestCase):
    def test_no_account_is_byte_identical(self):
        reg = _reg(_startable("pi"))
        base = [c["line"] for c in hm.picker_choices(reg, [])]
        cat = _cat([_h("pi")])
        for kw in ({"cat": cat}, at(cat, {"cwd": ROOT})):
            self.assertEqual([c["line"] for c in hm.picker_choices(reg, [], **kw)], base)
        self.assertNotIn("runs as", line(reg, "pi", cat=cat))
        # the status listing's ABSENT legend is untouched too
        text = hm.render_registry({"root": ROOT, "subject": "", "live": [], "cold": [],
                                   "absent": [{"harness": "pi", "egress": "vendor",
                                               "installed": True, "trust": {"verdict": "ok"}}]})
        self.assertNotIn("runs as", text)

    def test_harness_account(self):
        cat = _cat([_h("walled", unix_user="h-user")])
        text = line(_reg(_startable("walled")), "walled", cat=cat)
        self.assertIn("runs as h-user", text)
        self.assertNotIn(hm.PLACE_ACCOUNT_NOTE, text)

    def test_place_account(self):
        cat = _cat([_h("walled", unix_user="h-user"), _h("plain")], places={"lab": GUEST})
        walled = line(_reg(_startable("walled"), _startable("plain")), "walled", **at(cat))
        self.assertIn("runs as h-user", walled)  # not the folder's account
        plain = line(_reg(_startable("walled"), _startable("plain")), "plain", **at(cat))
        self.assertIn("runs as guest", plain)
        self.assertIn("account set by this place", plain)

    def test_defaults_account(self):
        cat = _cat([_h("walled", unix_user="h-user"), _h("plain")], defaults={"unix_user": "dvops"})
        self.assertIn("runs as dvops", line(_reg(_startable("plain")), "plain", cat=cat))
        self.assertIn("runs as h-user", line(_reg(_startable("walled")), "walled", cat=cat))

    def test_harness_account_beats_place(self):
        cat = _cat([_h("walled", unix_user="h-user")], places={"lab": GUEST})
        text = line(_reg(_startable("walled")), "walled", **at(cat))
        self.assertIn("runs as h-user", text)
        self.assertNotIn("guest", text)
        self.assertNotIn("account set by this place", text)

    def test_a_row_with_its_own_cwd_outside_the_place_is_not_given_the_place_account(self):
        # the launch moves to the row's own cwd before the place is looked up
        with tempfile.TemporaryDirectory() as own, \
                mock.patch.object(hm, "_uid_owns", return_value=True):
            cat = at(_cat([_h("pi", cwd=os.path.realpath(own))]))
            self.assertEqual(hm._runs_as(cat["cat"], cat["cat"]["harness"][0], ROOT), ("", False))
            text = line(_reg(_startable("pi")), "pi", **cat)
        self.assertNotIn("runs as", text)
        self.assertNotIn("refused", text)

    def test_a_catalog_refusal_is_said_on_the_row(self):
        cat = _cat([_h("pi", nono_profile="/p.json")])  # a wall with no account of its own
        with self.assertRaises(SystemExit):
            hm.confine_target(at(cat)["cat"], ROOT, cat["harness"][0])
        self.assertIn("launch would be refused", line(_reg(_startable("pi")), "pi", **at(cat)))

    def test_the_mark_needs_a_difference(self):
        cat = _cat([_h("pi")])
        self.assertIn("account set by this place", line(_reg(_startable("pi")), "pi", **at(cat)))
        # the place repeats what [defaults] already says: no difference, no mark
        same = _cat([_h("pi")], defaults={"unix_user": "guest"})
        self.assertNotIn("account set by this place", line(_reg(_startable("pi")), "pi", **at(same)))
        # the harness names its own account, here or anywhere: the place set nothing
        own = _cat([_h("pi", unix_user="h-user")])
        self.assertNotIn("account set by this place", line(_reg(_startable("pi")), "pi", **at(own)))
        # the harness happens to name the same account the place does
        alibi = _cat([_h("pi", unix_user="guest")])
        self.assertNotIn("account set by this place", line(_reg(_startable("pi")), "pi", **at(alibi)))
        # and without a place there is nothing to differ from
        self.assertNotIn("account set by this place", line(_reg(_startable("pi")), "pi", cat=cat))

    def test_long_account_at_80_columns(self):
        cat = _cat([_h("pi", unix_user="a" * 40)])
        row, plain = drawn(_reg(_startable("pi")), "pi", 80, cat=cat)
        self.assertLessEqual(hm.visible_len(row), 80)
        self.assertIn("runs as a", plain)    # the harness's account survives, shortened
        self.assertIn("…", plain)
        self.assertIn("pi runner", plain)    # the title was not cut

    def test_long_account_at_56_columns(self):
        cat = _cat([_h("pi", unix_user="a" * 40)])
        row, plain = drawn(_reg(_startable("pi")), "pi", 56, cat=cat)
        self.assertLessEqual(hm.visible_len(row), 56)
        self.assertIn("runs as a", plain)
        self.assertIn("…", plain)
        self.assertIn("pi runner", plain)

    def test_the_account_is_cut_before_the_title_is(self):
        cat = _cat([_h("pi", unix_user="a" * 40)])
        row, plain = drawn(_reg(_startable("pi", title="t" * 30)), "pi", 56, cat=cat)
        self.assertLessEqual(hm.visible_len(row), 56)
        self.assertNotIn("runs as", plain)   # the cell is gone entirely
        self.assertIn("…", plain)            # and only then did the title give
        # a wider row still names the harness's own account, never a folder value
        _, wide = drawn(_reg(_startable("pi", title="t" * 30)), "pi", 80, cat=cat)
        self.assertIn("runs as a", wide)
        self.assertIn("…", wide)

    def test_account_name_is_cleaned_before_printing(self):
        cat = _cat([_h("pi", unix_user="gu\nest\x07")])
        self.assertIn("runs as guest", line(_reg(_startable("pi")), "pi", cat=cat))


class NewOptionsAccount(unittest.TestCase):
    """The `n` chooser rows carry the same cell."""

    def setUp(self):
        self.inner = os.path.realpath(tempfile.mkdtemp())

    def test_rows_fit_the_terminal(self):
        cat = {"harness": [_h("first", title="t" * 24), _h("second", title="t" * 24)],
               "places": {"lab": {"cwd": self.inner, "unix_user": "guest"}}}
        for cols in (70, 84, 100):
            with mock.patch.object(hm, "installed", return_value=True), \
                 mock.patch.object(hm, "trust_match", return_value={"verdict": "ok"}), \
                 mock.patch.object(hm, "tui_ok", return_value=True), \
                 mock.patch.object(hm.shutil, "get_terminal_size", return_value=os.terminal_size((cols, 24))), \
                 mock.patch.object(hm, "menu", return_value=("cancel", 0)) as menu:
                hm.wizard(mock.Mock(mode="here"), cat, self.inner)
            drawn_rows = [hm.ANSI_RE.sub("", x) for x in menu.call_args[0][0] if "ttt" in x]
            self.assertEqual(len(drawn_rows), 2)
            for x in drawn_rows:
                self.assertLessEqual(len(x), cols, x)

    def test_wizard_rows(self):
        cat = {"harness": [_h("walled", unix_user="h-user"), _h("plain")],
               "places": {"lab": {"cwd": self.inner, "unix_user": "guest"}}}
        seen = {}

        def fake_choose(*a, **k):
            seen["rows"] = a[1]
            return None

        with mock.patch.object(hm.shutil, "get_terminal_size", return_value=os.terminal_size((120, 24))), \
             mock.patch.object(hm, "installed", return_value=True), \
             mock.patch.object(hm, "trust_match", return_value={"verdict": "ok"}), \
             mock.patch.object(hm, "choose", side_effect=fake_choose):
            self.assertFalse(hm.wizard(mock.Mock(mode="here"), cat, self.inner))
        rows = [hm.ANSI_RE.sub("", r) for r in seen["rows"]]
        walled = next(r for r in rows if r.startswith("walled"))
        plain = next(r for r in rows if r.startswith("plain"))
        self.assertIn("runs as h-user", walled)
        self.assertNotIn("guest", walled)
        self.assertIn("runs as guest", plain)
        self.assertIn("account set by this place", plain)


class JsonRunsAs(unittest.TestCase):
    """`status --json` new rows carry the per-harness account."""

    def setUp(self):
        self.inner = os.path.realpath(tempfile.mkdtemp())
        os.environ["COWBELL_STATE_DIR"] = tempfile.mkdtemp()

    def tearDown(self):
        os.environ.pop("COWBELL_STATE_DIR", None)

    def _payload(self, cat):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            reg = hm.cmd_registry(hm.Ctx(cwd=self.inner, live=hm.LiveSource()), cat, as_json=True)
        return reg, {r["harness"]: r for r in json.loads(buf.getvalue())["new"]}

    def test_runs_as_per_row_and_resolved_uid_unchanged(self):
        cat = {"harness": [_h("walled", unix_user="h-user"), _h("plain")],
               "places": {"lab": {"cwd": self.inner, "unix_user": "guest"}}}
        reg, new = self._payload(cat)
        self.assertEqual(reg["resolved_uid"], "guest")  # folder-level, as before
        self.assertEqual(new["walled"]["uid"], "h-user")
        self.assertEqual(new["plain"]["uid"], "guest")
        self.assertFalse(new["walled"]["would_refuse"])
        with mock.patch.object(hm, "_account_refused", _REFUSED):
            _reg_, new = self._payload(cat)
        self.assertEqual((new["walled"]["uid"], new["walled"]["would_refuse"]), ("h-user", True))


if __name__ == "__main__":
    unittest.main()
