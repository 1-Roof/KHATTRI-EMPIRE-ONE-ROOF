#!/usr/bin/env python3
"""Keep the working files in the owner's private Drive instead of in this repository.

pack  stores the checked-out files as two archives (code, large media), downloads
      them again and compares the git tree.
load  puts the stored files, plus every change saved since, into the workspace. A
      local bare repository becomes `origin`, so steps that push keep working.
save  stores what was pushed to that local origin as one small change file. Jobs
      only add change files, so two jobs at once cannot overwrite each other.
keep  stores result files (videos, reports) as one archive, instead of a public
      run artifact.
fetch brings the results of one run back.

Nothing here deletes or overwrites a stored file. Logs show counts and hashes only.
"""
from __future__ import annotations

import fnmatch
import glob
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&fields=id,size,md5Checksum"
FOLDER = "KHATTRI-EMPIRE-PRIVATE-WORKSPACE"
FOLDER_TYPE = "application/vnd.google-apps.folder"
MEDIA_FROM = 2_500_000  # bytes; larger files travel in the media archive
MIN_FILES = 500  # a skeleton checkout must never replace the real files
MERGER = "scripts/git_persist_state.py"
CHANGES = ".workspace-change.json"


HISTORY_BLOBS = "400k"  # older versions of larger files stay out of the history archive
HISTORY_DAYS = 28


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


class Drive:
    """The few Drive calls needed, with a login that sees only files it made."""

    def __init__(self, login: str):
        doc = json.loads(login)
        form = {"grant_type": "refresh_token", **{k: doc[k] for k in ("refresh_token", "client_id", "client_secret")}}
        request = urllib.request.Request("https://oauth2.googleapis.com/token", urllib.parse.urlencode(form).encode())
        self.token = json.loads(self._open(request).read())["access_token"]
        found = self.find(f"name = '{FOLDER}' and mimeType = '{FOLDER_TYPE}'")
        if found:
            self.folder = found[0]["id"]
        else:
            body = json.dumps({"name": FOLDER, "mimeType": FOLDER_TYPE}).encode()
            self.folder = json.loads(self._call(f"{API}?fields=id", body, "POST").read())["id"]

    @staticmethod
    def _open(request: urllib.request.Request, timeout: int = 600):
        for attempt in range(5):
            try:
                return urllib.request.urlopen(request, timeout=timeout)
            except urllib.error.HTTPError as exc:
                if exc.code not in (403, 429, 500, 502, 503, 504) or attempt == 4 or hasattr(request.data, "read"):
                    raise SystemExit(f"storage refused with HTTP {exc.code}") from None
                time.sleep(2 ** attempt * 2)
        raise AssertionError

    def _call(self, url: str, body=None, method: str = "GET", **headers: str):
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json", **headers}
        return self._open(urllib.request.Request(url, data=body, headers=headers, method=method))

    def find(self, query: str) -> list[dict]:
        out, page = [], ""
        while True:
            params = {"q": f"{query} and trashed = false", "orderBy": "createdTime", "pageSize": "1000",
                      "fields": "nextPageToken,files(id,name,size,createdTime,appProperties)"}
            if page:
                params["pageToken"] = page
            doc = json.loads(self._call(f"{API}?{urllib.parse.urlencode(params)}").read())
            out += doc.get("files", [])
            page = doc.get("nextPageToken", "")
            if not page:
                return out

    def kind(self, name: str) -> list[dict]:
        return self.find(f"'{self.folder}' in parents and appProperties has {{ key='kind' and value='{name}' }}")

    def put(self, path: Path, name: str, **props: str) -> str:
        meta = {"name": name, "parents": [self.folder], "appProperties": {**props, "sha256": sha256(path)}}
        place = self._call(UPLOAD, json.dumps(meta).encode(), "POST").headers["Location"]
        with path.open("rb") as handle:
            doc = json.loads(self._call(place, handle, "PUT", **{"Content-Length": str(path.stat().st_size),
                                                                 "Content-Type": "application/gzip"}).read())
        if int(doc["size"]) != path.stat().st_size:
            raise SystemExit("the stored file has another size than the one sent")
        return doc["id"]

    def get(self, item: dict, path: Path) -> Path:
        with self._call(f"{API}/{item['id']}?alt=media") as answer, path.open("wb") as handle:
            shutil.copyfileobj(answer, handle, 1 << 20)
        if sha256(path) != item["appProperties"]["sha256"]:
            raise SystemExit("a stored file came back changed")
        return path

    def item(self, file_id: str) -> dict:
        return json.loads(self._call(f"{API}/{file_id}?fields=id,name,size,createdTime,appProperties").read())

    def room(self) -> str:
        doc = json.loads(self._call("https://www.googleapis.com/drive/v3/about?fields=storageQuota").read())["storageQuota"]
        return f"{int(doc['usage']) / 1e9:.1f} of {int(doc.get('limit', 0)) / 1e9:.1f} GB used"

    def shared_with(self, file_id: str) -> list[str]:
        doc = json.loads(self._call(f"{API}/{file_id}?fields=permissions(type,role)").read())
        return sorted(f"{p['type']}:{p['role']}" for p in doc.get("permissions", []))


def write_tar(path: Path, root: Path, names: list[str]) -> None:
    with tarfile.open(path, "w:gz", compresslevel=6) as tar:
        for name in names:
            tar.add(root / name, name, recursive=False)


def unpack(path: Path, out: Path) -> None:
    with tarfile.open(path) as tar:
        # Python before 3.11.4 has no filters; the archives are our own either way.
        tar.extractall(out, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))


def tree_of(folder: Path) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        base = ["git", "--git-dir", tmp, "--work-tree", str(folder), "-c", "core.autocrlf=false"]
        subprocess.run(["git", "init", "-q", "--bare", tmp], check=True)
        subprocess.run([*base, "add", "-A", "-f"], check=True, cwd=folder)
        return subprocess.run([*base, "write-tree"], check=True, cwd=folder, capture_output=True, text=True).stdout.strip()


def merge_tool(folder: Path):
    """The repository's own rule for joining two versions of a state file."""
    path = folder / MERGER
    if not path.is_file():
        return lambda rel, old, new: new
    sys.dont_write_bytecode = True  # no cache folder in the workspace
    spec = importlib.util.spec_from_file_location("merger", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._merge_json


def inside(folder: Path, name: str) -> Path:
    target = folder / name
    if not target.resolve().is_relative_to(folder.resolve()) or ".git" in Path(name).parts:
        raise SystemExit("a stored change points outside the workspace")
    return target


def apply_change(archive: Path, folder: Path, merge) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        unpack(archive, Path(tmp))
        info = json.loads((Path(tmp) / CHANGES).read_text())
        for name in info["changed"]:
            target, new = inside(folder, name), Path(tmp) / name
            old = target.read_bytes() if target.is_file() else None
            target.parent.mkdir(parents=True, exist_ok=True)
            data = new.read_bytes()
            shutil.copy2(new, target)
            if name.endswith(".json") and old is not None:
                target.write_bytes(merge(name, old, data))
        for name in info["deleted"]:
            inside(folder, name).unlink(missing_ok=True)


def fetch(drive: Drive, folder: Path, media: bool) -> tuple[dict, list[dict]]:
    packs = drive.kind("code")
    if not packs:
        raise SystemExit("no stored workspace yet: run the pack job first")
    pack = packs[-1]
    with tempfile.TemporaryDirectory() as tmp:
        unpack(drive.get(pack, Path(tmp) / "code.tgz"), folder)
        if media:
            want = pack["appProperties"]["media"]
            item = next(m for m in drive.kind("media") if m["appProperties"]["key"] == want)
            unpack(drive.get(item, Path(tmp) / "media.tgz"), folder)
        since = [d for d in drive.kind("change") if d["createdTime"] > pack["appProperties"]["asof"][:23] + "Z"]
        merge = merge_tool(folder)
        with ThreadPoolExecutor(8) as pool:
            for path in pool.map(lambda c: drive.get(c, Path(tmp) / f"{c['id']}.change"), since):
                apply_change(path, folder, merge)
    return pack, since


def pack(drive: Drive, root: Path, asof: str = "") -> None:
    """`asof` names the newest saved change these files already hold; later ones still apply."""
    asof = asof or now()
    rows = [line.split("\t", 1) for line in git("ls-files", "-s", "-z", cwd=root).split("\0") if line]
    if len(rows) < MIN_FILES or not (root / MERGER).is_file():
        raise SystemExit(f"only {len(rows)} files here: this is not the full workspace, nothing stored")
    if git("status", "--porcelain", cwd=root).strip():
        raise SystemExit("the checkout has changes; nothing stored")
    big = [(meta, name) for meta, name in rows  # a package is evidence for the hygiene gate, so it travels with the code
           if (root / name).lstat().st_size >= MEDIA_FROM and not name.endswith(".zip")]
    names = {name for _, name in big}
    small = [name for _, name in rows if name not in names]
    tree = git("rev-parse", "HEAD^{tree}", cwd=root).strip()
    key = hashlib.sha256(json.dumps(sorted(big)).encode()).hexdigest()
    with tempfile.TemporaryDirectory() as tmp:
        media = next((m for m in drive.kind("media") if m["appProperties"]["key"] == key), None)
        if media is None:
            path = Path(tmp) / "media.tgz"
            write_tar(path, root, sorted(names))
            media = drive.item(drive.put(path, f"media-{key[:12]}.tar.gz", kind="media", key=key))
            print(f"stored media: {len(big)} files, {path.stat().st_size / 1e6:.1f} MB")
        code = next((p for p in drive.kind("code")[-1:] if p["appProperties"]["tree"] == tree), None)
        if code is None:
            path = Path(tmp) / "code.tgz"
            write_tar(path, root, small)
            code = drive.item(drive.put(path, f"code-{tree[:12]}.tar.gz", kind="code", tree=tree, media=key, asof=asof))
            print(f"stored code: {len(small)} files, {path.stat().st_size / 1e6:.1f} MB")
        # The restore test: only the archives, downloaded again.
        clean = Path(tmp) / "clean"
        clean.mkdir()
        for part in (code, media):
            unpack(drive.get(part, Path(tmp) / "part.tgz"), clean)
        if tree_of(clean) != tree:
            raise SystemExit("RESTORE TEST FAILED: the stored files differ")
        people = {p for i in (drive.folder, code["id"], media["id"]) for p in drive.shared_with(i)}
    if people != {"user:owner"}:
        raise SystemExit(f"the stored files are shared: {sorted(people)}")
    report(f"restore test passed: {len(rows)} files, tree {tree[:12]} equal; access: owner only; {drive.room()}")


def pack_history(drive: Drive, source: str) -> None:
    """Every commit of main with its small files, for the gates that check old commits."""
    if any(h["createdTime"] > (datetime.now(timezone.utc) - timedelta(days=HISTORY_DAYS)).isoformat() for h in drive.kind("history")):
        return
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "history"
        git("clone", "-q", "--bare", "--single-branch", "--branch", "main", f"--filter=blob:limit={HISTORY_BLOBS}", source,
            str(repo), cwd=Path(tmp))
        tip, count = (git(*q, cwd=repo).strip() for q in (("rev-parse", "main"), ("rev-list", "--count", "main")))
        git("remote", "remove", "origin", cwd=repo)
        for mark in (repo / "objects/pack").glob("*.promisor"):
            mark.unlink()
        path = Path(tmp) / "history.tgz"
        write_tar(path, repo, sorted(str(p.relative_to(repo)) for p in repo.rglob("*") if p.is_file() and "hooks" not in p.parts))
        drive.put(path, f"history-{tip[:12]}.tar.gz", kind="history", tip=tip)
        report(f"stored the history: {count} commits, {path.stat().st_size / 1e6:.1f} MB")


def start_repository(drive: Drive, root: Path, history: bool) -> None:
    if history:
        item = drive.kind("history")[-1]
        with tempfile.TemporaryDirectory() as tmp:
            path = drive.get(item, Path(tmp) / "history.tgz")
            (root / ".git").mkdir()
            unpack(path, root / ".git")
        for folder in ("refs/heads", "refs/tags", "objects/info"):
            (root / ".git" / folder).mkdir(parents=True, exist_ok=True)
        git("config", "core.bare", "false", cwd=root)
        git("config", "gc.auto", "0", cwd=root)  # tidying up would miss the files left out
    git("init", "-q", "-b", "main", cwd=root)


def load(drive: Drive, root: Path, media: bool, history: bool = False) -> str:
    temp = Path(os.environ["RUNNER_TEMP"])
    with tempfile.TemporaryDirectory(dir=temp) as tmp:
        item, changes = fetch(drive, Path(tmp), media)
        for old in root.iterdir():
            shutil.rmtree(old) if old.is_dir() and not old.is_symlink() else old.unlink()
        for new in Path(tmp).iterdir():
            shutil.move(new, root / new.name)
    start_repository(drive, root, history)
    git("config", "user.name", "github-actions[bot]", cwd=root)
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com", cwd=root)
    git("add", "-A", "-f", cwd=root)
    git("commit", "-q", "--allow-empty", "-m", "Private workspace", cwd=root)
    origin = temp / "private-origin.git"
    shutil.rmtree(origin, ignore_errors=True)
    git("clone", "-q", "--bare", str(root), str(origin), cwd=temp)
    git("remote", "add", "origin", str(origin), cwd=root)
    git("fetch", "-q", "origin", cwd=root)
    (temp / "private-base").write_text(git("rev-parse", "HEAD", cwd=root).strip())
    with open(os.environ["GITHUB_ENV"], "a") as env:
        env.write(f"PRIVATE_WORKSPACE_ORIGIN={origin}\n")
    count = len(git("ls-files", cwd=root).splitlines())
    report(f"loaded {count} files from private storage, {len(changes)} saved changes on top, packed tree {item['appProperties']['tree'][:12]}")
    return changes[-1]["createdTime"] if changes else item["appProperties"]["asof"]


def save(login: str) -> None:
    temp = Path(os.environ["RUNNER_TEMP"])
    origin, base = temp / "private-origin.git", (temp / "private-base").read_text()
    rows = git("diff", "--name-status", "--no-renames", "-z", base, "main", cwd=origin).split("\0")[:-1]
    pairs = list(zip(rows[::2], rows[1::2]))
    if not pairs:
        print("nothing was pushed, nothing to save")
        return
    info = {"changed": [n for s, n in pairs if s != "D"], "deleted": [n for s, n in pairs if s == "D"], "saved_at": now()}
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out"
        git("clone", "-q", str(origin), str(out), cwd=temp)
        (out / CHANGES).write_text(json.dumps(info))
        path = Path(tmp) / "change.tgz"
        write_tar(path, out, [CHANGES, *info["changed"]])
        run = "-".join(os.environ.get(k, "0") for k in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT"))
        Drive(login).put(path, f"change-{run}-{int(time.time())}.tar.gz", kind="change")
    report(f"saved to private storage: {len(info['changed'])} changed, {len(info['deleted'])} deleted")


def keep(drive: Drive, root: Path, name: str, wanted: str) -> None:
    """Same layout as a run artifact: names start below the paths' common folder."""
    files, bases = set(), []
    for line in filter(None, map(str.strip, wanted.splitlines())):
        path = os.path.join(root, line)
        head = path if not glob.has_magic(path) else path[:re.search(r"[*?[]", path).start()].rpartition("/")[0]
        bases.append(head if os.path.isdir(head) else os.path.dirname(head))
        for hit in glob.glob(path, recursive=True):
            files |= {hit} if os.path.isfile(hit) else {str(p) for p in Path(hit).rglob("*") if p.is_file()}
    if not files:
        print(f"::warning title=Private workspace::no files for {name}")
        return
    base = Path(os.path.commonpath(bases))
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "result.tgz"
        write_tar(path, base, sorted(os.path.relpath(f, base) for f in files))
        drive.put(path, f"result-{name}.tar.gz", kind="result", run=os.environ["GITHUB_RUN_ID"], result=name[:90])
        report(f"kept {len(files)} result files of {name} in private storage, {path.stat().st_size / 1e6:.1f} MB")


def bring(drive: Drive, run: str, pattern: str, out: Path, flat: bool) -> int:
    newest = {i["appProperties"]["result"]: i for i in drive.kind("result")
              if i["appProperties"]["run"] == run and fnmatch.fnmatch(i["appProperties"]["result"], pattern)}
    with tempfile.TemporaryDirectory() as tmp:
        for name, item in newest.items():
            place = out if flat else out / name
            place.mkdir(parents=True, exist_ok=True)
            unpack(drive.get(item, Path(tmp) / "result.tgz"), place)
    print(f"brought {len(newest)} results back")
    return len(newest)


def report(text: str) -> None:
    print(f"::notice title=Private workspace::{text}")


def main() -> int:
    login = os.environ.get("INPUT_LOGIN", "")
    if not login:
        raise SystemExit("the storage login is missing")
    root = Path(os.environ["GITHUB_WORKSPACE"])
    mode = sys.argv[1]
    if mode == "save":
        save(login)
    elif mode == "pack":
        drive, asof = Drive(login), ""
        if not (root / MERGER).is_file():  # only the skeleton here: join the stored changes into a new archive
            asof = load(drive, root, True)
        elif os.environ.get("INPUT_HISTORY") == "true":
            pack_history(drive, f"https://github.com/{os.environ['GITHUB_REPOSITORY']}.git")
        pack(drive, root, asof)
    elif mode == "load":
        load(Drive(login), root, os.environ.get("INPUT_MEDIA") == "true", os.environ.get("INPUT_HISTORY") == "true")
    elif mode == "keep":
        keep(Drive(login), root, os.environ["INPUT_NAME"], os.environ["INPUT_PATH"])
    elif mode == "fetch":
        run = os.environ.get("INPUT_RUN-ID") or os.environ["GITHUB_RUN_ID"]
        flat = os.environ.get("INPUT_MERGE-MULTIPLE") == "true"
        if not bring(Drive(login), run, os.environ.get("INPUT_PATTERN") or "*", root / os.environ["INPUT_PATH"], flat):
            raise SystemExit("no kept results for that run")
    else:
        raise SystemExit(f"unknown mode {mode}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
