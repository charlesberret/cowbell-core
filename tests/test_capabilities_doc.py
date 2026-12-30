"""docs/capabilities.md must agree with the seed catalog, cell for cell.

The table's cell formats (the contract this file enforces):

| Harness        | `` `id` · Title``
| Resume         | `` `resume argv` `` plus, when set, `` · `session_id_flag` ``; ``—`` when both empty
| Model          | `` `model_flag` · N models ``; ``—`` when no model_flag
| Effort         | `` `effort_flag` · N levels `` or `` · typed `` (no levels listed); ``—`` when no effort_flag
| Tools allow    | `` `tools_allow_flag` `` or ``—``
| Tools deny     | `` `tools_deny_flag` `` or ``—``
| Other dirs     | `` `add_dir_flag` `` or ``—``
| Lanes g·y·r    | three words: ``yes`` argv appended, ``empty`` lane defined with no argv, ``no`` no preset
| Seat file      | `` `system_prompt_flag` `` (or legacy ``seat_flag``) or ``—``
| Preset class g·y·r | three words: ``os`` kernel-held, ``agent`` agent-honoured,
    ``requested`` unverifiable, ``no-limit`` a bypass lane, ``—`` no preset passed

The class is derived from the lane argv itself (a ``--sandbox`` value, a
known bypass flag or mode, a known agent-honoured flag) — argv this file
does not recognise gets ``requested``, the weaker class. The doc's claims
about the classes are checked against this derivation, not copied.
"""
import re
import tomllib
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SEED_PATH = REPO_ROOT / "harnesses.toml"
DOC_PATH = REPO_ROOT / "docs" / "capabilities.md"

HEADER = [
    "harness", "resume", "model", "effort", "tools allow", "tools deny",
    "other directories", "lanes g·y·r", "seat file", "preset class g·y·r",
]
LANES = ("green", "yellow", "red")
BACKTICK = re.compile(r"`([^`]*)`")

# The three classes the launch sheet shows for a lane, derived from the
# lane argv rather than asserted by the doc:
#   os         the kernel holds it (an account drop behind a nono wall, or
#              a recognised --sandbox value)
#   agent      the agent's own code honours it (permission modes, tool
#              sets, approval tiers)
#   requested  cowbell cannot show that anything holds it
#   no-limit   a bypass lane: no limit at all, none of the three words
#   —          no preset passed for that lane
OS_SANDBOX_VALUES = {"read-only", "workspace-write"}
AGENT_FLAGS = {"--permission-mode", "--tools", "--approval-mode"}
BYPASS_TOKENS = {
    "bypassPermissions", "dontAsk", "yolo", "--yolo",
    "--always-approve", "--dangerously-bypass-approvals-and-sandbox",
    "danger-full-access",
}


def load_seed() -> tuple[dict, list[dict]]:
    with open(SEED_PATH, "rb") as fh:
        cat = tomllib.load(fh)
    rows = list(cat.get("harness") or [])
    for h in rows:
        h.setdefault("kind", h["id"])
    return cat, rows


def _tok(tokens: list) -> str:
    return "`" + " ".join(tokens) + "`"


def _flag(value) -> str:
    return f"`{value}`" if value else "—"


def _lane_states(cat: dict, h: dict) -> str:
    lane_map = (cat.get("lanes") or {}).get(h.get("kind") or "", {})
    out = []
    for name in LANES:
        if name not in lane_map:
            out.append("no")
        else:
            out.append("yes" if lane_map[name] else "empty")
    return " ".join(out)


def _class_from_argv(argv: list[str]) -> str:
    """The class a lane's appended argv can claim, weakest when unrecognised."""
    if not argv:
        return "no-limit"  # a defined lane that asks the agent for nothing (pi's red)
    if any(tok in BYPASS_TOKENS for tok in argv):
        return "no-limit"
    for i, tok in enumerate(argv[:-1]):
        if tok == "--sandbox" and argv[i + 1] in OS_SANDBOX_VALUES:
            return "os"  # codex puts an OS sandbox on the commands it runs
    if any(tok in AGENT_FLAGS for tok in argv):
        return "agent"
    return "requested"  # unknown argv: cowbell cannot say who honours it


def _lane_class(cat: dict, h: dict, name: str) -> str:
    lane_map = (cat.get("lanes") or {}).get(h.get("kind") or "", {})
    if name not in lane_map:
        return "—"  # the kind has no preset for this lane; nothing is passed
    if (h.get("wall") or "") == "door":
        return "requested"  # the command raises its own wall; cowbell does not verify it
    if (h.get("unix_user") or "").strip():
        return "os"  # refuses without a wall; behind nono the kernel holds it
    if h.get("command"):  # a wrapper keeps its script's flags unless it opted in
        if name != (h.get("lane") or ""):
            return "—"
        return "requested"  # the script may ignore the appended flag
    return _class_from_argv(list(lane_map[name]))


def _lane_classes(cat: dict, h: dict) -> str:
    return " ".join(_lane_class(cat, h, name) for name in LANES)


def expected_cells(cat: dict, h: dict) -> list[str]:
    resume = list(h.get("resume") or [])
    sid = h.get("session_id_flag") or ""
    resume_parts = [_tok(resume) if resume else "—"]
    if sid:
        resume_parts.append(_flag(sid))
    resume_cell = " · ".join(resume_parts) if not (resume == [] and not sid) else "—"

    models = h.get("models") or []
    model_flag = h.get("model_flag")
    model_cell = f"{_tok(model_flag)} · {len(models)} models" if model_flag else "—"

    effort_flag = h.get("effort_flag")
    efforts = h.get("efforts") or []
    if not effort_flag:
        effort_cell = "—"
    elif efforts:
        effort_cell = f"{_tok(effort_flag)} · {len(efforts)} levels"
    else:
        effort_cell = f"{_tok(effort_flag)} · typed"

    return [
        f"`{h['id']}` · {h.get('title') or ''}",
        resume_cell,
        model_cell,
        effort_cell,
        _flag(h.get("tools_allow_flag")),
        _flag(h.get("tools_deny_flag")),
        _flag(h.get("add_dir_flag")),
        _lane_states(cat, h),
        _flag(h.get("system_prompt_flag") or h.get("seat_flag")),
        _lane_classes(cat, h),
    ]


def parse_doc_table(text: str) -> tuple[list, list[list[str]]]:
    header, rows = None, []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            if header is not None and rows:
                break  # table ended
            continue
        cells = [c.strip() for c in s.strip().strip("|").split("|")]
        if header is None:
            if cells and cells[0].lower() == "harness":
                header = [c.lower() for c in cells]
            continue
        if set("".join(cells)) <= set("-: "):
            continue  # |---|---| separator
        rows.append(cells)
    return header, rows


class CapabilitiesDoc(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat, cls.seed_rows = load_seed()
        cls.header, cls.doc_rows = parse_doc_table(DOC_PATH.read_text())

    def test_table_header_matches_contract(self):
        self.assertIsNotNone(self.header, "no table headed `| Harness |` in docs/capabilities.md")
        self.assertEqual(self.header, HEADER)
        for i, row in enumerate(self.doc_rows):
            self.assertEqual(len(row), len(HEADER), f"row {i}: {row!r}")

    def test_harness_rows_match_seed_both_directions(self):
        doc_ids = []
        for row in self.doc_rows:
            m = BACKTICK.match(row[0])
            doc_ids.append(m.group(1) if m else row[0])
        seed_ids = [h["id"] for h in self.seed_rows]
        parts = []
        missing = [i for i in seed_ids if i not in doc_ids]
        extra = [i for i in doc_ids if i not in seed_ids]
        if missing:
            parts.append("seed harnesses missing from docs/capabilities.md: " + ", ".join(missing))
        if extra:
            parts.append("rows in docs/capabilities.md with no seed harness: " + ", ".join(extra))
        if doc_ids != seed_ids and not parts:
            parts.append(f"row order differs from seed order: doc {doc_ids} vs seed {seed_ids}")
        self.assertEqual(parts, [], "\n".join(parts))

    def test_every_cell_matches_seed(self):
        by_id = {}
        for row in self.doc_rows:
            m = BACKTICK.match(row[0])
            if m:
                by_id[m.group(1)] = row
        for h in self.seed_rows:
            with self.subTest(harness=h["id"]):
                self.assertIn(h["id"], by_id)
                self.assertEqual(by_id[h["id"]], expected_cells(self.cat, h))

    def test_doc_defines_each_class_word(self):
        text = DOC_PATH.read_text()
        for word in ("os", "agent", "requested", "no-limit", "—"):
            with self.subTest(word=word):
                self.assertIn(f"**{word}**", text,
                              f"docs/capabilities.md does not define the class {word!r}")


if __name__ == "__main__":
    unittest.main()
