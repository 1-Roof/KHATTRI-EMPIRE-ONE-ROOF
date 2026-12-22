import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import empire_agent_dispatch_cycle as cycle


def roles():
    return json.loads((ROOT / "config/owner-direction-responsibility-registry.json").read_text())["roles"]


def valid_receipt():
    return {"schema": "EMPIRE_AGENT_DISPATCH_V1",
            "execution_scope": "LOCAL_CONTROL_CHECKS_NOT_INDEPENDENT_AGENT_EXECUTION",
            "lanes_ok": 1, "lanes_total": 1, "agent_workers_verified": 0,
            "results": {"security": {"ok": False, "checks": {"review": False, "count": 2}}}}


def valid_answer():
    return json.dumps({"role_id": 18, "summary": "Review the failed security lane.",
                       "rationale": "The local dispatch receipt marks its review check false.",
                       "next_step": "Inspect the exact failed check and create a reviewed remediation note.",
                       "confidence": "medium", "owner_decision_required": True})


def test_dispatch_receipt_is_bounded_and_only_carries_scalars():
    safe = cycle.validate_dispatch(valid_receipt(), roles())
    assert safe["results"]["security"]["checks"] == {"review": False, "count": 2}
    bad = valid_receipt()
    bad["results"]["security"]["checks"] = {"x": ["secret"]}
    assert cycle.validate_dispatch(bad, roles())["results"]["security"]["checks"] == {}


def test_dispatch_scope_and_registry_fail_closed():
    bad = valid_receipt()
    bad["execution_scope"] = "independent agents"
    try:
        cycle.validate_dispatch(bad, roles())
    except ValueError as exc:
        assert str(exc) == "dispatch_scope_invalid"
    else:
        raise AssertionError("invalid scope accepted")


def test_model_recommendation_schema_and_role_are_validated():
    result = cycle.validate_recommendation(valid_answer(), roles())
    assert result["role_id"] == 18 and result["owner_decision_required"] is True
    for answer in ("not json", valid_answer().replace('"role_id": 18', '"role_id": 999'),
                   valid_answer().replace('"confidence": "medium"', '"confidence": "certain"')):
        try:
            cycle.validate_recommendation(answer, roles())
        except ValueError:
            pass
        else:
            raise AssertionError("invalid model answer accepted")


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
    assert report["recommendation"]["role_id"] == 18
    assert report["execution_scope"].endswith("NO_AUTONOMOUS_ACTION")
    assert report["recommendation"] is not None


def test_invalid_model_json_is_rejected_without_handoff(tmp_path, monkeypatch):
    monkeypatch.setattr(cycle, "dispatch", lambda fast: valid_receipt())
    monkeypatch.setattr(cycle.adapter, "generate", lambda *a, **k: {
        "ok": True, "text": "GREEN", "provider": "test", "trail": [], "paid": False})
    report = cycle.run_cycle(out_path=tmp_path / "cycle.json")
    assert report["cycle_state"] == "MODEL_ANSWER_REJECTED"
    assert report["recommendation"] is None
