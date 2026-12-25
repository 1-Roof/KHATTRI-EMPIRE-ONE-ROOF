import importlib.util
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "empire_audit_recount.py"
_spec = importlib.util.spec_from_file_location("empire_audit_recount", SCRIPT_PATH)
RECOUNT = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(RECOUNT)


def _doc(rows_by_section):
    parts = []
    for sec, rows in rows_by_section.items():
        parts.append("## %s. Section" % sec)
        parts.append("")
        parts.append("| Item | Status |")
        parts.append("|---|---|")
        parts.extend(rows)
        parts.append("")
    return "\n".join(parts)


class RealDocTests(unittest.TestCase):
    def test_live_doc_counts(self):
        text = (REPO_ROOT / "docs" / "EMPIRE-AUDIT-STATUS.md").read_text(
            encoding="utf-8"
        )
        result = RECOUNT.recount_text(text)
        self.assertEqual(result["unparsed"], [])
        self.assertEqual(result["total"], 49)
        self.assertEqual(
            result["totals"],
            {"Done": 25, "Partial": 18, "Sirf Likha": 2, "Missing": 4},
        )
        self.assertEqual(result["asli_pct"], 51.0)
        self.assertEqual(result["likha_pct"], 91.8)


class MissingColumnTrapTests(unittest.TestCase):
    """Regression for the Run 41/42 hand-count failure.

    Section 2 has a column literally named "Missing", and the Facebook
    row has "Missing" in its Video-60FPS cell while its Status is
    Partial. A first-match cell-text parser counts both wrongly.
    """

    TRAP_DOC = """## 2. Channels

| Channel | Video 60 FPS | Missing | Status | % (asli) |
|---|---|---|---|---|
| Facebook Toonbaazi | Missing | Page binding, owner GO, cleared clip | Partial | 0 |
| Trading (paper-only) | - | Lambi paper history | Done | 100 |
"""

    def test_header_and_descriptive_missing_cells_are_not_status(self):
        result = RECOUNT.recount_text(self.TRAP_DOC)
        self.assertEqual(result["unparsed"], [])
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["totals"]["Partial"], 1)
        self.assertEqual(result["totals"]["Done"], 1)
        self.assertEqual(result["totals"]["Missing"], 0)


class FailLoudTests(unittest.TestCase):
    def test_unknown_status_is_unparsed(self):
        doc = _doc({"1": ["| Alpha | Banaya |"]})
        result = RECOUNT.recount_text(doc)
        self.assertEqual(len(result["unparsed"]), 1)
        self.assertEqual(result["unparsed"][0][2], "Banaya")

    def test_main_exit_code(self):
        good = _doc(
            {
                "1": ["| Alpha | Done |"],
                "2": ["| Beta | Partial |"],
                "3": ["| Gamma | Sirf Likha |"],
                "4": ["| Delta | Missing |"],
            }
        )
        bad = _doc(
            {
                "1": ["| Alpha | Done |"],
                "2": ["| Beta | Partial |"],
                "3": ["| Gamma | Banaya |"],
                "4": ["| Delta | Missing |"],
            }
        )
        with tempfile.TemporaryDirectory() as td:
            good_path = Path(td) / "good.md"
            bad_path = Path(td) / "bad.md"
            good_path.write_text(good, encoding="utf-8")
            bad_path.write_text(bad, encoding="utf-8")
            self.assertEqual(RECOUNT.main([str(good_path)]), 0)
            self.assertEqual(RECOUNT.main([str(bad_path)]), 2)


if __name__ == "__main__":
    unittest.main()
