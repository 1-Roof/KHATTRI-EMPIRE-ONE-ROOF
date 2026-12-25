"""`tests_green` must be a measurement, not a variable nobody sets.

Before 2026-12-25 the platform cell read
``os.environ.get("EMPIRE_TESTS_GREEN") == "1"``. No workflow in the empire sets
that variable, so the cell scored ``False`` every day while the whole 5,000+ test
suite was passing on every pull request. A boolean fed by an environment variable
nobody writes is not evidence.

The cell now reads ``state/empire-test-suite-receipt.json`` -- written by
``scripts/empire_test_suite_receipt.py`` from a real run of the suite (or from the
junit XML a CI job already produced). The guards below keep it honest in both
directions: a fresh green receipt counts, and a stale, red, small or missing one
never does.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import empire_test_suite_receipt as receipt  # noqa: E402
from scripts import overall_empire_score as score  # noqa: E402


def _doc(passed=5200, failed=0, age_days=0.0):
    finished = datetime.now(timezone.utc) - timedelta(days=age_days)
    return {
        "schema": receipt.SCHEMA,
        "finished_at_utc": finished.isoformat(),
        "counts": {"total": passed + failed, "passed": passed, "failed": failed, "skipped": 4},
        "ok": failed == 0,
    }


@pytest.fixture()
def green(monkeypatch):
    monkeypatch.delenv("EMPIRE_TESTS_GREEN", raising=False)
    monkeypatch.setattr(score, "_read_state", lambda rel: _doc())
    return score._tests_green()


class TestTheCellReadsARealReceipt:
    def test_a_fresh_green_receipt_counts(self, monkeypatch):
        monkeypatch.delenv("EMPIRE_TESTS_GREEN", raising=False)
        monkeypatch.setattr(score, "_read_state", lambda rel: _doc())
        assert score._tests_green() is True

    def test_no_receipt_is_not_green(self, monkeypatch):
        monkeypatch.delenv("EMPIRE_TESTS_GREEN", raising=False)
        monkeypatch.setattr(score, "_read_state", lambda rel: {})
        assert score._tests_green() is False

    def test_a_red_receipt_is_not_green(self, monkeypatch):
        monkeypatch.delenv("EMPIRE_TESTS_GREEN", raising=False)
        monkeypatch.setattr(score, "_read_state", lambda rel: _doc(failed=1))
        assert score._tests_green() is False

    def test_a_tiny_suite_is_not_green(self, monkeypatch):
        """"5 passed" is not the empire's suite; a partial run must not count."""
        monkeypatch.delenv("EMPIRE_TESTS_GREEN", raising=False)
        monkeypatch.setattr(score, "_read_state", lambda rel: _doc(passed=5))
        assert score._tests_green() is False

    def test_a_stale_receipt_expires(self, monkeypatch):
        monkeypatch.delenv("EMPIRE_TESTS_GREEN", raising=False)
        monkeypatch.setattr(score, "_read_state", lambda rel: _doc(age_days=receipt.MAX_AGE_DAYS + 1))
        assert score._tests_green() is False

    def test_a_receipt_with_a_broken_date_is_not_green(self, monkeypatch):
        monkeypatch.delenv("EMPIRE_TESTS_GREEN", raising=False)
        doc = _doc()
        doc["finished_at_utc"] = "not-a-date"
        monkeypatch.setattr(score, "_read_state", lambda rel: doc)
        assert score._tests_green() is False

    def test_the_env_override_still_works(self, monkeypatch):
        monkeypatch.setenv("EMPIRE_TESTS_GREEN", "1")
        monkeypatch.setattr(score, "_read_state", lambda rel: {})
        assert score._tests_green() is True


class TestTheWriterRecordsWhatReallyHappened:
    def _xml(self, tmp_path, tests, failures, errors=0, skipped=0):
        path = tmp_path / "suite.xml"
        path.write_text(
            '<?xml version="1.0"?><testsuites><testsuite tests="%d" failures="%d" errors="%d" skipped="%d"/></testsuites>'
            % (tests, failures, errors, skipped),
            encoding="utf-8",
        )
        return path

    def test_junit_counts_are_read_exactly(self, tmp_path):
        counts = receipt.parse_junit(self._xml(tmp_path, 5200, 2, 1, 10))
        assert counts == {"total": 5200, "passed": 5187, "failed": 3, "skipped": 10}

    def test_a_green_run_is_recorded_green(self, tmp_path):
        junit = self._xml(tmp_path, 5200, 0, 0, 12)
        counts = receipt.parse_junit(junit)
        doc = receipt.build_receipt(counts, command=["pytest"], exit_code=0, duration_s=61.0,
                                    started="2026-12-25T00:00:00+00:00", junit_path=junit, xdist=0)
        assert doc["ok"] is True and doc["verdict"] == "SUITE_GREEN"
        assert doc["authorizes_publish"] is False
        assert doc["publish_authorized"] is False

    def test_a_red_run_can_never_be_recorded_green(self, tmp_path):
        junit = self._xml(tmp_path, 5200, 3)
        counts = receipt.parse_junit(junit)
        doc = receipt.build_receipt(counts, command=["pytest"], exit_code=1, duration_s=61.0,
                                    started="2026-12-25T00:00:00+00:00", junit_path=junit, xdist=0)
        assert doc["ok"] is False and doc["verdict"] == "SUITE_RED"

    def test_a_crash_with_no_tests_is_not_green(self, tmp_path):
        junit = self._xml(tmp_path, 0, 0)
        counts = receipt.parse_junit(junit)
        doc = receipt.build_receipt(counts, command=["pytest"], exit_code=4, duration_s=1.0,
                                    started="2026-12-25T00:00:00+00:00", junit_path=junit, xdist=0)
        assert doc["ok"] is False and doc["verdict"] == "SUITE_DID_NOT_RUN"

    def test_the_writer_only_counts_a_real_threshold(self):
        """The threshold is declared once and the score's floor matches it."""
        assert receipt.MIN_PASSED == score.TESTS_GREEN_MIN_PASSED
        assert receipt.MAX_AGE_DAYS == score.TESTS_GREEN_MAX_AGE_DAYS

    def test_pytest_summary_counts_real_tests_not_subtest_cases(self):
        """pytest-subtests writes every subtest as its own junit <testcase>."""
        counts = receipt.parse_summary(
            "4 failed, 5516 passed, 93 skipped, 3 xfailed, 128 warnings, 10101 subtests passed in 1060.52s"
        )
        assert counts["passed"] == 5516
        assert counts["failed"] == 4
        assert counts["subtests_passed"] == 10101
        assert counts["total"] == 5616  # 5516 + 4 + 93 + 3, not the XML's 15,717

    def test_collection_errors_count_as_failures(self):
        counts = receipt.parse_summary("3 errors, 12 passed in 1.2s")
        assert counts["failed"] == 3 and counts["passed"] == 12

    def test_no_summary_line_is_none(self):
        assert receipt.parse_summary("") is None
        assert receipt.parse_summary("nothing ran here") is None

    def test_the_written_file_round_trips(self, tmp_path):
        junit = self._xml(tmp_path, 5300, 0, 0, 3)
        out = tmp_path / "receipt.json"
        code = receipt.main(["--from-junit", str(junit), "--out", str(out)])
        doc = json.loads(out.read_text(encoding="utf-8"))
        assert code == 0
        assert doc["schema"] == receipt.SCHEMA and doc["verdict"] == "SUITE_GREEN"
        assert set(doc["counts"]) == {"total", "passed", "failed", "skipped"}
