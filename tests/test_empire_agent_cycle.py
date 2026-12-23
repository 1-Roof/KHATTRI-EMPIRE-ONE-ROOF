import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import empire_agent_dispatch_cycle as cycle


ROLE = "security_gatekeeper"


def roles():
    return cycle.load_roles()


def valid_receipt():
    return {"schema": "EMPIRE_AGENT_DISPATCH_V1",
            "execution_scope": "LOCAL_CONTROL_CHECKS_NOT_INDEPENDENT_AGENT_EXECUTION",
            "lanes_ok": 1, "lanes_total": 1, "agent_workers_verified": 0,
            "results": {"security": {"ok": False, "checks": {"review": False, "count": 2}}}}


def valid_answer():
    return json.dumps({"role_id": ROLE, "summary": "Review the failed security lane.",
                       "rationale": "The local dispatch receipt marks its review check false.",
                       "next_step": "Inspect the exact failed check and create a reviewed remediation note.",
                       "confidence": "medium", "owner_decision_required": True})


def test_dispatch_receipt_is_bounded_and_only_carries_scalars():
    safe = cycle.validate_dispatch(valid_receipt())
    assert safe["results"]["security"]["checks"] == {"review": False, "count": 2}
    bad = valid_receipt()
    bad["results"]["security"]["checks"] = {"x": ["secret"]}
    assert cycle.validate_dispatch(bad)["results"]["security"]["checks"] == {}


def test_dispatch_scope_fails_closed():
    bad = valid_receipt()
    bad["execution_scope"] = "independent agents"
    try:
        cycle.validate_dispatch(bad)
    except ValueError as exc:
        assert str(exc) == "dispatch_scope_invalid"
    else:
        raise AssertionError("invalid scope accepted")


def test_model_recommendation_schema_and_role_are_validated():
    result = cycle.validate_recommendation(valid_answer(), roles())
    assert result["role_id"] == ROLE and result["owner_decision_required"] is True
    for answer in ("not json", valid_answer().replace(f'"{ROLE}"', '"no_such_role"'),
                   valid_answer().replace('"confidence": "medium"', '"confidence": "certain"')):
        try:
            cycle.validate_recommendation(answer, roles())
        except ValueError:
            pass
        else:
            raise AssertionError("invalid model answer accepted")


def test_only_one_fence_around_the_whole_answer_is_unwrapped():
    plain = cycle.validate_recommendation(valid_answer(), roles())
    for fenced in (f"```json\n{valid_answer()}\n```", f"```\n{valid_answer()}\n```\n"):
        assert cycle.validate_recommendation(fenced, roles()) == plain
    for bad in (f"Here you go:\n```json\n{valid_answer()}\n```", f"```json\n{valid_answer()}",
                f"```json\n{valid_answer()}\n```\n```json\n{valid_answer()}\n```"):
        with pytest.raises(ValueError, match="model_response_not_json"):
            cycle.validate_recommendation(bad, roles())


def test_unavailable_model_creates_honest_no_action_receipt(tmp_path, monkeypatch):
    monkeypatch.setattr(cycle, "dispatch", lambda fast: valid_receipt())
    monkeypatch.setattr(cycle.adapter, "generate", lambda *a, **k: {
        "ok": False, "paid": False, "trail": [], "reason": "no_provider_answered"})
    report = cycle.run_cycle(out_path=tmp_path / "cycle.json")
    assert report["cycle_state"] == "MODEL_UNAVAILABLE_NO_RECOMMENDATION"
    assert report["recommendation"] is None
    assert report["dispatch"]["agent_workers_verified"] == 0
    assert json.loads((tmp_path / "cycle.json").read_text()) == report


def test_valid_model_answer_is_recommendation_not_execution(tmp_path, monkeypatch):
    monkeypatch.setattr(cycle, "dispatch", lambda fast: valid_receipt())
    monkeypatch.setattr(cycle.adapter, "generate", lambda *a, **k: {
        "ok": True, "text": valid_answer(), "provider": "test", "model": "fixture",
        "trail": [{"id": "test", "state": "OK"}], "paid": False})
    report = cycle.run_cycle(out_path=tmp_path / "cycle.json")
    assert report["cycle_state"] == "HANDOFF_RECOMMENDED_OWNER_REVIEW_REQUIRED"
    assert report["recommendation"]["role_id"] == ROLE
    assert report["execution_scope"].endswith("NO_AUTONOMOUS_ACTION")
    assert report["recommendation"]["assigned_responsibility"].startswith("Public surface scans")
    assert report["recommendation"]["accountability_owner"] == "one_roof_core"


def test_invalid_model_json_is_rejected_without_handoff(tmp_path, monkeypatch):
    monkeypatch.setattr(cycle, "dispatch", lambda fast: valid_receipt())
    monkeypatch.setattr(cycle.adapter, "generate", lambda *a, **k: {
        "ok": True, "text": "GREEN", "provider": "test", "trail": [], "paid": False})
    report = cycle.run_cycle(out_path=tmp_path / "cycle.json")
    assert report["cycle_state"] == "MODEL_ANSWER_REJECTED"
    assert report["recommendation"] is None


def test_roles_are_the_existing_teams_and_not_a_second_list():
    teams = json.loads((ROOT / "config/channel-agent-teams.json").read_text(encoding="utf-8"))["teams"]
    expected = [a["id"] for t in teams.values() for a in (t["manager"], *t["workers"])]
    assert [role["id"] for role in roles()] == expected
    assert ROLE in expected


def test_every_test_file_the_checks_run_exists():
    source = (ROOT / "scripts/empire_agent_dispatch.py").read_text(encoding="utf-8")
    modules = re.findall(r'_pytest_check\("(\w+)"\)', source)
    assert modules
    assert [m for m in modules if not (ROOT / f"tests/test_{m}.py").is_file()] == []


@pytest.mark.parametrize("doc", [
    {"schema": "OTHER", "teams": {}},
    {"schema": "CHANNEL_AGENT_TEAMS_V1", "teams": {}},
    {"schema": "CHANNEL_AGENT_TEAMS_V1", "teams": {"T": {"manager": {"id": "m", "duty": "d"}}}},
    {"schema": "CHANNEL_AGENT_TEAMS_V1", "teams": {"T": {
        "manager": {"id": "m", "duty": "d"}, "workers": [{"id": "m", "duty": "d"}]}}},
    {"schema": "CHANNEL_AGENT_TEAMS_V1", "teams": {"T": {
        "manager": {"id": "m", "duty": " "}, "workers": []}}},
])
def test_invalid_team_file_is_an_error(tmp_path, doc):
    path = tmp_path / "teams.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError):
        cycle.load_roles(path)


@pytest.mark.parametrize("answer, code, level", [
    (True, 0, "::notice title=Empire triage::HANDOFF_RECOMMENDED_OWNER_REVIEW_REQUIRED role=" + ROLE),
    (False, 3, "::warning title=Empire triage::MODEL_UNAVAILABLE_NO_RECOMMENDATION role=none"),
])
def test_exit_code_tells_no_answer_from_success(tmp_path, monkeypatch, capsys, answer, code, level):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(cycle, "dispatch", lambda fast: valid_receipt())
    monkeypatch.setattr(cycle.adapter, "generate", lambda *a, **k: {
        "ok": answer, "text": valid_answer(), "provider": "test", "trail": [], "paid": False})
    assert cycle.main(["--write", str(tmp_path / "cycle.json")]) == code
    assert level in capsys.readouterr().out


@pytest.mark.parametrize("script_exit, step_exit", [(0, 0), (3, 0), (1, 1), (2, 2)])
def test_workflow_hides_no_crash(tmp_path, script_exit, step_exit):
    text = (ROOT / ".github/workflows/empire-agent-dispatch.yml").read_text(encoding="utf-8")
    assert "continue-on-error" not in text
    body = text.split("        run: |\n", 1)[1].split("      - name:", 1)[0]
    fake = tmp_path / "python3"
    fake.write_text(f"#!/bin/sh\nexit {script_exit}\n", encoding="utf-8")
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
    assert subprocess.run(["bash", "-e", "-c", textwrap.dedent(body)], env=env).returncode == step_exit
