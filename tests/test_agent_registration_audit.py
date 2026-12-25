import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = REPO_ROOT / "scripts" / "agent_registration_audit.py"
_spec = importlib.util.spec_from_file_location("agent_registration_audit", SCRIPT_PATH)
AUDIT = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(AUDIT)


def _mini_root(td: Path, *, break_artifact=False, break_agent_ref=False):
    (td / "config").mkdir(parents=True)
    (td / "scripts").mkdir()
    (td / ".github" / "workflows").mkdir(parents=True)
    (td / ".claude" / "skills").mkdir(parents=True)
    (td / "scripts" / "lane_one.py").write_text("# lane\n", encoding="utf-8")
    artifact = "scripts/missing_lane.py" if break_artifact else "scripts/lane_one.py"
    teams = {
        "teams": {
            "CH1": {
                "manager": {"id": "ch1_director", "live_artifacts": [artifact]},
                "workers": [{"id": "ch1_worker", "live_artifacts": ["scripts/lane_one.py"]}],
            }
        }
    }
    (td / "config" / "channel-agent-teams.json").write_text(
        json.dumps(teams), encoding="utf-8"
    )
    registry = {"runtime_agents": ["integrity_agent"], "creative_agents": ["showrunner"]}
    (td / "config" / "agent-registry.json").write_text(
        json.dumps(registry), encoding="utf-8"
    )
    refs = "" if break_agent_ref else "integrity_agent showrunner lane-workflow"
    (td / "config" / "pipeline-registry.json").write_text(
        json.dumps({"refs": refs}), encoding="utf-8"
    )
    (td / ".github" / "workflows" / "lane-workflow.yml").write_text(
        "name: lane\n", encoding="utf-8"
    )
    for skill in AUDIT.EMPIRE_SKILLS:
        (td / ".claude" / "skills" / skill).mkdir(parents=True)
    (td / "scripts" / "scoped_pr_validation.py").write_text(
        " ".join(AUDIT.EMPIRE_SKILLS), encoding="utf-8"
    )
    roster = {"roles": [{"role_id": "a.01", "activation_state": "ACTIVE"}]}
    (td / "config" / "empire-322-agent-roster.json").write_text(
        json.dumps(roster), encoding="utf-8"
    )
    return td


class LiveRepoTests(unittest.TestCase):
    def test_live_repo_registration_complete(self):
        result = AUDIT.audit(REPO_ROOT)
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["duties_total"], 46)
        self.assertEqual(result["duties_with_artifacts"], 46)
        self.assertEqual(result["named_agents_total"], 34)
        self.assertEqual(result["named_agents_backed"], 34)
        self.assertEqual(result["workflows_total"], result["workflows_registered"])
        self.assertEqual(result["empire_skills_registered"], 9)
        self.assertEqual(result["roster_roles"], 322)
        self.assertEqual(result["roster_unique_ids"], 322)


class SyntheticRootTests(unittest.TestCase):
    def test_clean_mini_root_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root = _mini_root(Path(td))
            result = AUDIT.audit(root)
            self.assertEqual(result["findings"], [])
            self.assertEqual(AUDIT.main([str(root)]), 0)

    def test_missing_artifact_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = _mini_root(Path(td), break_artifact=True)
            result = AUDIT.audit(root)
            self.assertTrue(any("artifact missing" in f for f in result["findings"]))
            self.assertEqual(AUDIT.main([str(root)]), 2)

    def test_unreferenced_named_agent_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = _mini_root(Path(td), break_agent_ref=True)
            result = AUDIT.audit(root)
            self.assertTrue(any("integrity_agent" in f for f in result["findings"]))
            self.assertEqual(AUDIT.main([str(root)]), 2)


if __name__ == "__main__":
    unittest.main()
