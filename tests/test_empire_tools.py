"""Added tools: only proven ones may be called working, and nothing leaks or publishes."""
from __future__ import annotations

import io
import json
import os
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from scripts import empire_tools, free_llm_adapter, free_router

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


class CatalogTests(unittest.TestCase):
    def test_every_added_tool_is_fixed_and_has_a_proof_that_runs(self):
        text = (WORKFLOWS / "empire-tools-proof.yml").read_text(encoding="utf-8")
        matrix = set(re.search(r"tool: \[(.+)\]", text).group(1).split(", "))
        self.assertEqual(matrix, set(empire_tools.PROOFS))
        for tool in empire_tools.catalog().values():
            with self.subTest(tool["id"]):
                self.assertIn(tool["status"], ("added", "in_use", "available", "needs_gpu", "refused"))
                self.assertEqual(tool["proof"], tool["status"] in ("added", "in_use", "available"))
                self.assertTrue(tool["why"] and tool["licence"])
                if tool["proof"]:
                    self.assertIn(tool.get("proved_by", tool["id"]), matrix)
                if tool["status"] == "added":
                    self.assertTrue(tool["pin"])
                if "skill" in tool:
                    self.assertRegex(tool["pin"], r"\A[0-9a-f]{40}\Z")

    def test_the_router_is_the_version_the_catalog_names(self):
        self.assertEqual(empire_tools.catalog()["router"]["pin"], free_router.COMMIT)

    def test_a_proof_that_did_not_run_is_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "ffmpeg.json").write_text(json.dumps({"proof": "ffmpeg", "ok": True}))
            result = empire_tools.collect(Path(tmp))
        self.assertEqual(result["working"], ["ffmpeg"])
        self.assertIn("router", result["failed"])
        self.assertIn("audiocraft", result["not_added"])

    def test_a_big_repository_gives_only_the_skills_the_catalog_names(self):
        def fetch(repo, commit, folder):
            for name in ("lighting", "unwanted"):
                (folder / "all" / name).mkdir(parents=True)
                (folder / "all" / name / "SKILL.md").write_text("---\nname: x\ndescription: y\n---\n")
            (folder / "all" / "references").mkdir()
            (folder / "LICENSE").write_text("MIT")
            return folder
        tool = {"id": "many", "pin": "a" * 40, "skill": {"repo": "o/r", "path": "all", "only": ["lighting"], "shared": ["references"]}}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(empire_tools, "fetch", fetch), \
                mock.patch.object(empire_tools, "catalog", return_value={"many": tool}):
            rows = empire_tools.install_skills(Path(tmp))
            placed = sorted(p.name for p in Path(tmp).iterdir())
            self.assertTrue(Path(tmp, "lighting", "LICENSE").is_file())
        self.assertEqual(([row["id"] for row in rows], placed), (["lighting"], ["lighting", "references"]))

    def test_a_tool_that_costs_money_or_has_no_licence_is_never_added(self):
        for name in ("editroom", "claude_code", "lygia", "remotion_skills", "onyx", "infinall", "veoaifree"):
            self.assertEqual(empire_tools.catalog()[name]["status"], "refused")

    def test_a_crashing_tool_is_reported_not_raised(self):
        with mock.patch.dict(empire_tools.PROOFS, {"ffmpeg": mock.Mock(side_effect=RuntimeError("broken"))}):
            row = empire_tools.prove("ffmpeg")
        self.assertEqual((row["ok"], row["reason"]), (False, "broken"))

    def test_the_proof_workflow_holds_no_secret_and_cannot_publish(self):
        text = (WORKFLOWS / "empire-tools-proof.yml").read_text(encoding="utf-8")
        self.assertNotIn("secrets.", text)
        self.assertNotIn("arena/", text)

    def test_nemotron_is_asked_without_our_environment_and_may_use_no_tool(self):
        calls = []

        def run(*command, **_):
            calls.append([str(part) for part in command])
            if "models" in calls[-1]:
                return "opencode/big-pickle\nopencode/nemotron-a-free\nopencode/nemotron-b-free\n"
            if "opencode/nemotron-a-free" in calls[-1]:
                raise RuntimeError("busy")
            return json.dumps({"type": "text", "part": {"text": "GREEN"}}) + "\n"

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(empire_tools, "npm"), \
                mock.patch.object(empire_tools, "run", run):
            facts = empire_tools.prove_nemotron(Path(tmp))
            settings = json.loads(Path(tmp, "opencode.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["permission"], {"*": "deny"})
        self.assertTrue(all(call[:2] == ["env", "-i"] for call in calls))
        self.assertEqual(facts["answers"]["opencode/nemotron-b-free"], "GREEN")
        self.assertIn("busy", facts["answers"]["opencode/nemotron-a-free"])
        self.assertFalse(facts["nemotron_3_ultra_free_here"])

    def test_the_two_kept_skills_carry_their_licence(self):
        for name in ("ponytail", "humanizer"):
            folder = ROOT / ".claude" / "skills" / name
            self.assertIn(f"name: {name}", (folder / "SKILL.md").read_text(encoding="utf-8"))
            self.assertIn("MIT", (folder / "LICENSE").read_text(encoding="utf-8"))


class RouterTests(unittest.TestCase):
    ADDRESS = {"FREELLMAPI_URL": "http://127.0.0.1:9", "FREELLMAPI_KEY": "router-hidden", "FREELLMAPI_TIMEOUT": "120"}

    def test_the_key_reaches_only_the_command(self):
        child, out, err = mock.Mock(), io.StringIO(), io.StringIO()
        with mock.patch.object(free_router, "start", return_value=(child, self.ADDRESS)), \
                mock.patch.object(free_router.subprocess, "run", return_value=mock.Mock(returncode=7)) as run, \
                redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(free_router.main(["ask"]), 7)
        self.assertEqual(run.call_args.kwargs["env"]["FREELLMAPI_KEY"], "router-hidden")
        self.assertNotIn("router-hidden", out.getvalue() + err.getvalue())
        self.assertNotIn("FREELLMAPI_KEY", os.environ)
        child.kill.assert_called_once_with()

    def test_a_router_that_does_not_start_leaves_the_next_brain_its_turn(self):
        with mock.patch.object(free_router, "start", side_effect=RuntimeError("no")), \
                mock.patch.object(free_router.subprocess, "run") as run, redirect_stderr(io.StringIO()):
            self.assertEqual(free_router.main(["ask"]), 3)
        run.assert_not_called()

    def test_the_orchestrator_asks_the_router_before_the_small_local_model(self):
        text = (WORKFLOWS / "empire-agent-dispatch.yml").read_text(encoding="utf-8")
        self.assertLess(text.index("scripts/free_router.py"), text.index("scripts/runner_brain.py"))

    def test_the_adapter_waits_as_long_as_the_router_needs(self):
        hop = next(p for p in free_llm_adapter.PROVIDERS if p["id"] == "freellmapi")
        answer = {"choices": [{"message": {"content": "GREEN"}}]}
        with mock.patch.dict(os.environ, self.ADDRESS), \
                mock.patch.object(free_llm_adapter, "_post_json", return_value=answer) as post:
            self.assertEqual(free_llm_adapter.CALLERS["freellmapi"](hop, self.ADDRESS["FREELLMAPI_URL"], "p", "s"), "GREEN")
        self.assertEqual(post.call_args.args[3], 120)


if __name__ == "__main__":
    unittest.main()
