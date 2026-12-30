"""lane_caveat(): the one-line caveat a codex argv implies.

Codex permission profiles (default_permissions) do not compose with the older
sandbox settings: --sandbox, or sandbox_mode in any loaded config (a -c
override counts), makes codex ignore the profile — and danger-full-access or
--yolo removes the sandbox outright (learn.chatgpt.com/docs/permissions).
"""
import sys
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cowbell as hm  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent

PROFILES = "codex permission profiles are ignored"
NO_SANDBOX = "codex runs with no sandbox"

CODEX = {
    "id": "codex", "kind": "codex", "models": [], "model_flag": ["--model"],
    "effort_flag": ["-c", "model_reasoning_effort={}"], "resume": ["resume"],
}
WRAPPER = {"id": "cx", "kind": "codex", "title": "cx", "command": "/opt/house/cx",
           "lane": "yellow", "models": [], "resume": []}
CLAUDE = {"id": "claude", "kind": "claude", "models": [], "model_flag": ["--model"],
          "resume": ["--resume"]}

CAT = {
    "defaults": {"lane": "yellow"},
    "lanes": {
        "codex": {"green": ["--sandbox", "read-only"],
                  "yellow": ["--sandbox", "workspace-write"],
                  "red": ["--dangerously-bypass-approvals-and-sandbox"]},
        "claude": {"green": ["--permission-mode", "plan"]},
    },
    "harness": [CODEX, WRAPPER, CLAUDE],
}


class LaneCaveat(unittest.TestCase):
    def caveat(self, argv, h=CODEX):
        return hm.lane_caveat(h, argv)

    def test_sandbox_modes_ignore_profiles(self):
        self.assertEqual(self.caveat(["--sandbox", "read-only"]), PROFILES)
        self.assertEqual(self.caveat(["--sandbox", "workspace-write"]), PROFILES)
        self.assertEqual(self.caveat(["-s", "read-only"]), PROFILES)
        self.assertEqual(self.caveat(["-s", "workspace-write"]), PROFILES)

    def test_sandbox_equals_forms(self):
        self.assertEqual(self.caveat(["--sandbox=read-only"]), PROFILES)
        self.assertEqual(self.caveat(["--sandbox=workspace-write"]), PROFILES)
        self.assertEqual(self.caveat(["-s=read-only"]), PROFILES)
        self.assertEqual(self.caveat(["-sworkspace-write"]), PROFILES)

    def test_danger_full_access_is_no_sandbox(self):
        self.assertEqual(self.caveat(["--sandbox", "danger-full-access"]), NO_SANDBOX)
        self.assertEqual(self.caveat(["--sandbox=danger-full-access"]), NO_SANDBOX)
        self.assertEqual(self.caveat(["-s", "danger-full-access"]), NO_SANDBOX)

    def test_bypass_flags_are_no_sandbox(self):
        self.assertEqual(self.caveat(["--dangerously-bypass-approvals-and-sandbox"]), NO_SANDBOX)
        self.assertEqual(self.caveat(["--yolo"]), NO_SANDBOX)

    def test_config_sandbox_mode_overrides(self):
        self.assertEqual(self.caveat(["-c", "sandbox_mode=read-only"]), PROFILES)
        self.assertEqual(self.caveat(["-c", "sandbox_mode=workspace-write"]), PROFILES)
        self.assertEqual(self.caveat(["--config", "sandbox_mode=workspace-write"]), PROFILES)
        self.assertEqual(self.caveat(["--config=sandbox_mode=read-only"]), PROFILES)
        self.assertEqual(self.caveat(["-csandbox_mode=read-only"]), PROFILES)
        self.assertEqual(self.caveat(["-c=sandbox_mode=read-only"]), PROFILES)
        self.assertEqual(self.caveat(["-c", 'sandbox_mode="read-only"']), PROFILES)
        self.assertEqual(self.caveat(["-c", "sandbox_mode=danger-full-access"]), NO_SANDBOX)

    def test_other_config_keys_say_nothing(self):
        self.assertEqual(self.caveat(["-c", "model_reasoning_effort=high"]), "")
        self.assertEqual(self.caveat(["-c", "projects./tmp/x.sandbox_mode=read-only"]), "")

    def test_no_sandbox_words_is_silent(self):
        self.assertEqual(self.caveat([]), "")
        self.assertEqual(self.caveat(["--model", "gpt-5.2", "--add-dir", "/tmp/x"]), "")

    def test_option_values_are_not_flags(self):
        # --add-dir's value is a path; "/tmp/--yolo" is no flag.
        self.assertEqual(self.caveat(["-m", "x", "--add-dir", "/tmp/--yolo"]), "")

    def test_passthrough_words_are_not_options(self):
        self.assertEqual(self.caveat(["--", "--yolo"]), "")
        self.assertEqual(self.caveat(["--", "--sandbox", "read-only"]), "")
        self.assertEqual(self.caveat(["--sandbox", "read-only", "--", "--yolo"]), PROFILES)

    def test_flags_outrank_config_overrides(self):
        # codex resolves the mode as sandbox_mode_override.or(self.sandbox_mode):
        # a flag sets the override, so it decides wherever it sits in argv.
        self.assertEqual(self.caveat(["--yolo", "-c", "sandbox_mode=read-only"]), NO_SANDBOX)
        self.assertEqual(self.caveat(["-c", "sandbox_mode=read-only", "--yolo"]), NO_SANDBOX)
        self.assertEqual(self.caveat(["--sandbox", "danger-full-access",
                                      "-c", "sandbox_mode=read-only"]), NO_SANDBOX)
        self.assertEqual(self.caveat(["-c", "sandbox_mode=danger-full-access",
                                      "--sandbox", "read-only"]), PROFILES)
        self.assertEqual(self.caveat(["--sandbox", "read-only",
                                      "-c", "sandbox_mode=danger-full-access"]), PROFILES)

    def test_unreadable_or_unknown_mode_is_silent(self):
        # Never imply a sandbox that may not be there.
        self.assertEqual(self.caveat(["--sandbox", "bogus"]), "")
        self.assertEqual(self.caveat(["--sandbox=bogus"]), "")
        self.assertEqual(self.caveat(["--sandbox"]), "")
        self.assertEqual(self.caveat(["-c", "sandbox_mode=bogus"]), "")
        # An unreadable flag is still the override: -c cannot rescue it.
        self.assertEqual(self.caveat(["--sandbox", "-c", "sandbox_mode=read-only"]), "")
        # A later, readable flag still decides.
        self.assertEqual(self.caveat(["--sandbox", "bogus", "--sandbox", "read-only"]), PROFILES)

    def test_caveat_fits_one_56_col_line(self):
        for argv in (["--sandbox", "read-only"], ["--yolo"], ["-c", "sandbox_mode=read-only"]):
            got = self.caveat(argv)
            self.assertTrue(got)
            self.assertLessEqual(len(got), 56, got)

    def test_build_argv_lanes(self):
        self.assertEqual(self.caveat(hm.build_argv(CAT, CODEX, lane="green")), PROFILES)
        self.assertEqual(self.caveat(hm.build_argv(CAT, CODEX, lane="yellow")), PROFILES)
        self.assertEqual(self.caveat(hm.build_argv(CAT, CODEX, lane="red")), NO_SANDBOX)

    def test_resume_argv(self):
        argv = hm.build_argv(CAT, CODEX, lane="green", resume_id="abc-123")
        self.assertEqual(argv[:2], ["resume", "abc-123"])
        self.assertEqual(self.caveat(argv), PROFILES)
        argv = hm.build_argv(CAT, CODEX, lane="red", resume_id="abc-123")
        self.assertEqual(argv[:2], ["resume", "abc-123"])
        self.assertEqual(self.caveat(argv), NO_SANDBOX)

    def test_wrapper_kind_codex(self):
        # A wrapper's own baked-in flags are invisible, but the argv cowbell adds still reads.
        argv = hm.build_argv(CAT, WRAPPER, lane="yellow")
        self.assertEqual(self.caveat(argv, WRAPPER), PROFILES)
        self.assertEqual(self.caveat(["--sandbox", "read-only"], WRAPPER), PROFILES)
        self.assertEqual(self.caveat([], WRAPPER), "")

    def test_non_codex_kinds_are_silent(self):
        self.assertEqual(self.caveat(["--sandbox", "read-only"], CLAUDE), "")
        self.assertEqual(self.caveat(hm.build_argv(CAT, CLAUDE, lane="green"), CLAUDE), "")


class SeedLaneCaveat(unittest.TestCase):
    """The shipped [lanes.codex] presets read the same through lane_caveat."""

    @classmethod
    def setUpClass(cls):
        with open(REPO_ROOT / "harnesses.toml", "rb") as fh:
            cls.cat = tomllib.load(fh)
        cls.codex = next(h for h in cls.cat["harness"] if h.get("kind") == "codex")

    def test_seeded_codex_lanes(self):
        for lane, want in (("green", PROFILES), ("yellow", PROFILES), ("red", NO_SANDBOX)):
            with self.subTest(lane=lane):
                argv = hm.build_argv(self.cat, self.codex, lane=lane)
                self.assertEqual(hm.lane_caveat(self.codex, argv), want)

    def test_effort_override_is_not_a_sandbox(self):
        argv = hm.build_argv(self.cat, self.codex, effort="high")
        self.assertIn("model_reasoning_effort=high", argv)
        self.assertEqual(hm.lane_caveat(self.codex, argv), "")


if __name__ == "__main__":
    unittest.main()
