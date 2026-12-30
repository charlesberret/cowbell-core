"""A deny list that would not reach the agent stops the launch.

`tools_deny_flag` is the only way a deny list gets to an agent. Without it, or
on a wrapper handed a list its row does not set, the launch, a resume and a dry
run all refuse, and nothing is started or recorded.
"""
import contextlib
import io
import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cowbell as hm  # noqa: E402

SEED = tomllib.loads((Path(__file__).resolve().parent.parent / "harnesses.toml").read_text())
SID = "11111111-2222-4333-8444-555555555555"


class RefuseLostDeny(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        env = {"COWBELL_CONFIG_DIR": f"{self.root}/cfg", "COWBELL_STATE_DIR": f"{self.root}/st"}
        for d in env.values():
            os.mkdir(d)
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        rows = {h["id"]: dict(h) for h in SEED["harness"]}
        self.claude, self.codex = rows["claude"], rows["codex"]
        self.cat = {"defaults": {}, "lanes": SEED["lanes"], "harness": [self.claude, self.codex]}

    def refused(self, h, deny, why, **kw):
        for start in (self.here, self.tab, self.shown):
            with self.subTest(start=start.__name__), self.assertRaises(SystemExit) as e:
                start(h, deny, **kw)
            msg = str(e.exception)
            self.assertIn(f"{h['id']} cannot deny {deny!r}", msg)
            self.assertIn(why, msg)

    def here(self, h, deny, **kw):
        return hm.here_command(self.cat, h, "n", deny=deny, **kw)[0]

    def tab(self, h, deny, **kw):
        ctx = mock.Mock(cwd=self.root)
        with mock.patch.object(hm, "create_tab", side_effect=AssertionError("a pane was opened")), \
             mock.patch.object(hm, "split_pane", side_effect=AssertionError("a pane was opened")):
            hm.raise_harness(self.cat, h, "n", self.root, ctx, deny=deny, **kw)

    def shown(self, h, deny, mode="tab", **kw):
        sp = hm.LaunchSpec(harness=h["id"], name="n", deny=deny, **kw)
        return hm.command_words(self.cat, h, sp, self.root, mode)

    def test_a_harness_with_no_deny_flag_refuses(self):
        self.refused(self.codex, "Bash", "no tools_deny_flag")

    def test_a_resume_refuses_too(self):
        self.refused(self.codex, "Bash", "no tools_deny_flag", resume_id=SID)

    def test_a_wrapper_refuses_a_list_its_row_does_not_set(self):
        w = {**self.claude, "id": "wrap", "command": "/opt/wrap", "tools_deny": "Bash"}
        self.assertTrue(hm.is_wrapper(w))
        self.refused(w, "Write", "its own row sets")
        self.assertIn("--disallowedTools", self.shown(w, "Bash"))

    def test_a_wrapper_with_no_deny_flag_refuses_its_own_list(self):
        w = {**self.codex, "id": "wrap", "command": "/opt/wrap", "tools_deny": "Bash"}
        self.refused(w, "Bash", "no tools_deny_flag")

    def test_a_delivered_list_and_no_list_launch_as_before(self):
        cmd = self.here(self.claude, "Bash")
        self.assertEqual(cmd[cmd.index("--disallowedTools") + 1], "Bash")
        self.assertEqual(self.here(self.codex, ""), ["codex"])

    def new(self, h, **kw):
        out = io.StringIO()
        live = mock.Mock()
        live.agents.return_value = []
        ctx = hm.Ctx(cwd=self.root, mode="here", live=live, launch=mock.Mock())
        with contextlib.redirect_stdout(out), mock.patch.object(hm, "unavailable_reason", return_value=""), \
             mock.patch.object(hm, "gate"), mock.patch.object(hm, "live_names", return_value=set()), \
             self.assertRaises(SystemExit) as e:
            hm.cmd_new(ctx, {**self.cat, "harness": [self.claude, h]}, hid=h["id"], dry_run=True, **kw)
        return str(e.exception), out.getvalue()

    def test_a_dry_run_refuses_a_flag_and_a_catalog_list(self):
        for h, kw in ((self.codex, {"deny": "Bash"}), ({**self.codex, "tools_deny": "Bash"}, {})):
            with self.subTest(kw=kw):
                msg, sheet = self.new(h, **kw)
                self.assertIn("codex cannot deny 'Bash'", msg)
                self.assertIn("cannot deny", sheet)
                self.assertFalse(os.path.exists(f"{self.root}/st/roster.json"))


if __name__ == "__main__":
    unittest.main()
