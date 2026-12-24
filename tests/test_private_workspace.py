"""The private copy of the workspace: restore, joining of results, and the public skeleton."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def module(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


ws = module("private_workspace", ".github/actions/private-workspace/workspace.py")
skeleton = module("public_skeleton", "scripts/build_public_skeleton.py")


class FakeDrive(ws.Drive):
    """The same interface over a folder."""

    def __init__(self, place: Path):
        self.place, self.items, self.folder, self.people = place, [], "folder", ["user:owner"]

    def kind(self, name):
        return [i for i in self.items if i["appProperties"]["kind"] == name]

    def put(self, path, name, **props):
        file_id = str(len(self.items))
        shutil.copy(path, self.place / file_id)
        self.items.append({"id": file_id, "name": name, "createdTime": ws.now()[:23] + "Z",
                           "appProperties": {**props, "sha256": ws.sha256(path)}})
        return file_id

    def item(self, file_id):
        return self.items[int(file_id)]

    def get(self, item, path):
        shutil.copy(self.place / item["id"], path)
        return path

    def room(self):
        return "1 of 15 GB used"

    def shared_with(self, file_id):
        return self.people


class PrivateWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(mock.patch.object(ws, "MIN_FILES", 4))
        self.enterContext(mock.patch.object(ws, "MEDIA_FROM", 50_000))
        (self.tmp / "drive").mkdir()
        self.drive = FakeDrive(self.tmp / "drive")
        self.public = self.tmp / "public"
        for name, data in {"a.txt": "one", "run.sh": "#!/bin/sh\n", ".gitignore": "state/\n", "video.mp4": "v" * 60_000,
                           "state/premium-audit.json": json.dumps({"entries": []})}.items():
            path = self.public / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(data)
        (self.public / "run.sh").chmod(0o755)
        (self.public / "scripts").mkdir()
        shutil.copy(ROOT / ws.MERGER, self.public / ws.MERGER)
        ws.git("init", "-q", "-b", "main", cwd=self.public)
        ws.git("add", "-A", "-f", cwd=self.public)
        ws.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x", cwd=self.public)

    def runner(self, name: str, media: bool = False) -> tuple[Path, dict]:
        """A fresh machine whose workspace holds only the skeleton."""
        temp, root = self.tmp / name, self.tmp / name / "work"
        root.mkdir(parents=True)
        (root / "README.md").write_text("skeleton")
        env = {"RUNNER_TEMP": str(temp), "GITHUB_ENV": str(temp / "env"), "GITHUB_RUN_ID": name}
        with mock.patch.dict(os.environ, env):
            ws.load(self.drive, root, media)
        return root, env

    def save(self, env: dict) -> None:
        with mock.patch.dict(os.environ, env), mock.patch.object(ws, "Drive", lambda login: self.drive):
            ws.save("login")

    def persist(self, root: Path, env: dict, *files: str) -> None:
        origin = Path(env["GITHUB_ENV"]).read_text().strip().split("=", 1)
        done = subprocess.run(
            ["python3", "-B", str(root / ws.MERGER), "--branch", "some/branch", "--message", "m", "--files", *files], cwd=root,
            env={**os.environ, origin[0]: origin[1], "GH_TOKEN": "x", "GITHUB_REPOSITORY": "nobody/nothing"},
            capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_what_is_stored_comes_back_equal(self):
        ws.pack(self.drive, self.public)
        root, _ = self.runner("r", media=True)
        self.assertFalse((root / "README.md").exists(), "the skeleton is replaced")
        self.assertEqual(ws.git("rev-parse", "HEAD^{tree}", cwd=root), ws.git("rev-parse", "HEAD^{tree}", cwd=self.public))
        light, _ = self.runner("light")
        self.assertFalse((light / "video.mp4").exists())
        self.assertEqual(ws.git("status", "--porcelain", cwd=light), "")
        ws.pack(self.drive, self.public)
        self.assertEqual(len(self.drive.items), 2, "the same files are not stored twice")

    def test_two_jobs_at_once_keep_both_results(self):
        ws.pack(self.drive, self.public)
        jobs = [self.runner(n) for n in ("one", "two")]
        for i, (root, env) in enumerate(jobs):
            (root / "state/premium-audit.json").write_text(
                json.dumps({"entries": [{"channel": f"CH{i}", "graded_at_utc": f"2026-01-0{i + 1}"}]}))
            self.persist(root, env, "state/premium-audit.json")
            self.save(env)
        after, env = self.runner("after")
        rows = json.loads((after / "state/premium-audit.json").read_text())["entries"]
        self.assertEqual([r["channel"] for r in rows], ["CH0", "CH1"])
        before = len(self.drive.items)
        self.save(env)
        self.assertEqual(len(self.drive.items), before, "nothing pushed, nothing stored")

    def test_packing_from_storage_keeps_a_change_saved_meanwhile(self):
        ws.pack(self.drive, self.public)
        jobs = [self.runner(n) for n in ("one", "two")]
        for i, (root, env) in enumerate(jobs):
            (root / "out").mkdir()
            (root / f"out/{i}.json").write_text(f'{{"n": {i}}}')
            self.persist(root, env, f"out/{i}.json")
        self.save(jobs[0][1])
        temp, root = self.tmp / "pack", self.tmp / "pack/work"
        root.mkdir(parents=True)
        with mock.patch.dict(os.environ, {"RUNNER_TEMP": str(temp), "GITHUB_ENV": str(temp / "env")}):
            asof = ws.load(self.drive, root, True)
            self.save(jobs[1][1])  # arrives between loading and packing
            ws.pack(self.drive, root, asof)
        self.assertEqual(len(self.drive.kind("code")), 2)
        after, _ = self.runner("after")
        self.assertTrue((after / "out/0.json").exists() and (after / "out/1.json").exists())
        self.assertEqual(self.drive.items[-1]["appProperties"]["kind"], "code")

    def test_a_skeleton_or_a_shared_folder_is_refused(self):
        with mock.patch.object(ws, "MIN_FILES", 500), self.assertRaisesRegex(SystemExit, "not the full workspace"):
            ws.pack(self.drive, self.public)
        self.assertEqual(self.drive.items, [])
        self.drive.people = ["anyone:reader", "user:owner"]
        with self.assertRaisesRegex(SystemExit, "shared"):
            ws.pack(self.drive, self.public)

    def test_old_commits_come_along_when_asked(self):
        first = ws.git("rev-parse", "HEAD", cwd=self.public).strip()
        (self.public / "a.txt").write_text("two")
        ws.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "y", cwd=self.public)
        ws.git("config", "uploadpack.allowFilter", "true", cwd=self.public)
        for _ in range(2):
            ws.pack_history(self.drive, self.public.as_uri())
        self.assertEqual(len(self.drive.kind("history")), 1)
        ws.pack(self.drive, self.public)
        temp, root = self.tmp / "h", self.tmp / "h/work"
        root.mkdir(parents=True)
        env = {"RUNNER_TEMP": str(temp), "GITHUB_ENV": str(temp / "env"), "GITHUB_RUN_ID": "h"}
        with mock.patch.dict(os.environ, env):
            ws.load(self.drive, root, False, True)
        ws.git("merge-base", "--is-ancestor", first, "HEAD", cwd=root)
        self.assertEqual(ws.git("show", f"{first}:a.txt", cwd=root), "one")
        (root / "new.json").write_text("{}")
        self.persist(root, env, "new.json")
        self.save(env)
        self.assertTrue((self.runner("after")[0] / "new.json").exists())

    def test_kept_results_come_back_with_the_layout_of_an_artifact(self):
        for name in ("run/out/a.mp4", "run/out/deep/b.json", "state/log.json"):
            (self.tmp / name).parent.mkdir(parents=True, exist_ok=True)
            (self.tmp / name).write_text(name)
        with mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "7"}):
            ws.keep(self.drive, self.tmp, "one-7", "run/out/\nstate/log.json\nmissing/")
            ws.keep(self.drive, self.tmp, "two-7", "run/out/*.mp4")
            ws.keep(self.drive, self.tmp, "none-7", "nothing/")
        out = self.tmp / "back"
        self.assertEqual(ws.bring(self.drive, "7", "*", out, False), 2)
        self.assertEqual((out / "one-7/run/out/deep/b.json").read_text(), "run/out/deep/b.json")
        self.assertTrue((out / "two-7/a.mp4").is_file())
        self.assertEqual(ws.bring(self.drive, "8", "*", out, False), 0)
        self.assertEqual(ws.bring(self.drive, "7", "one-*", self.tmp / "flat", True), 1)
        self.assertTrue((self.tmp / "flat/state/log.json").is_file())

    def test_a_change_cannot_leave_the_workspace(self):
        for name in ("../x", "/etc/x", ".git/config", "a/../../x"):
            with self.subTest(name), self.assertRaises(SystemExit):
                ws.inside(self.tmp / "public", name)


class PublicSkeletonTests(unittest.TestCase):
    def test_every_job_that_checks_out_also_loads_the_private_files(self):
        import yaml

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            skeleton.build(ROOT, out)
            allowed = {*skeleton.KEEP}
            for path in out.rglob("*"):
                rel = path.relative_to(out).as_posix()
                if path.is_file():
                    self.assertTrue(rel in allowed or rel.startswith(".github/workflows/"), rel)
            for path in (out / ".github/workflows").glob("*.yml"):
                self.assertNotIn("load-artifact@", path.read_text(encoding="utf-8"), path.name)
                for job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].values():
                    self.assertFalse([s for s in job.get("steps", []) if "with" in s and not s["with"]], path.name)
                    uses = [s.get("uses", "") for s in job.get("steps", [])]
                    for i, step in enumerate(uses):
                        if step.startswith("actions/checkout@"):
                            self.assertEqual(uses[i + 1], "./.github/actions/private-workspace", path.name)

    def test_the_readme_stays_a_name_a_line_and_the_licence(self):
        lines = [line for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertLessEqual(len(lines), 4)
        self.assertIn("PolyForm Strict License 1.0.0", lines[-1])


if __name__ == "__main__":
    unittest.main()
