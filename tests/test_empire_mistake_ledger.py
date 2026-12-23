"""The council lane of empire_agent_dispatch runs this file on every triage."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import empire_mistake_ledger as ledger


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "LEDGER", tmp_path / "state" / "mistake-ledger.jsonl")
    monkeypatch.setattr(ledger, "RULES", tmp_path / "config" / "mistake-rules.json")
    # A first add() appends to the seed list itself, so give each test its own.
    monkeypatch.setattr(ledger, "SEED", list(ledger.SEED))
    return tmp_path


def test_committed_rules_name_a_cause_and_a_rule():
    rules = json.loads(ledger.RULES.read_text(encoding="utf-8"))["rules"]
    assert rules and len({rule["id"] for rule in rules}) == len(rules)
    for rule in rules:
        assert all(rule[key].strip() for key in ("correction", "root_cause", "rule", "status"))


def test_missing_rules_file_is_seeded_and_an_existing_one_is_kept(files):
    assert ledger.ensure_rules()["rules"] == ledger.SEED
    ledger.RULES.write_text(json.dumps({"rules": [{"id": "own"}]}), encoding="utf-8")
    assert ledger.ensure_rules()["rules"] == [{"id": "own"}]


def test_a_correction_reaches_both_the_ledger_and_the_rules(files):
    seeded = len(ledger.SEED)
    ledger.add("first", "cause one", "rule one")
    ledger.add("dusra", "cause two", "rule two")
    lines = [json.loads(line) for line in ledger.LEDGER.read_text(encoding="utf-8").splitlines()]
    assert [line["correction"] for line in lines] == ["first", "dusra"]
    rules = json.loads(ledger.RULES.read_text(encoding="utf-8"))["rules"]
    assert len(rules) == seeded + 2
    assert rules[-1]["root_cause"] == "cause two" and rules[-1]["status"] == "active"


def test_a_correction_without_a_root_cause_is_refused(files, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["ledger", "add", "--correction", "x", "--rule", "y"])
    with pytest.raises(SystemExit) as stop:
        ledger.main()
    assert stop.value.code == 2
    assert not ledger.LEDGER.exists()
