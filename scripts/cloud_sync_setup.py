#!/usr/bin/env python3
"""One-time owner setup: give the scheduled cloud sync a login that lasts.

Run it on your own computer, logged in to GitHub with `gh auth login`:

  python scripts/cloud_sync_setup.py drive
  python scripts/cloud_sync_setup.py dropbox

Before "drive" (Google Cloud Console, once):
  1. Enable the Google Drive API.
  2. OAuth consent screen: add only the scope .../auth/drive.file, then press
     "Publish app". In "Testing" status Google ends the login after 7 days.
  3. Credentials -> OAuth client ID -> Desktop app.
Before "dropbox" (dropbox.com/developers/apps, once):
  1. Create app -> Scoped access -> App folder.
  2. Permissions: tick files.content.write, then Submit.

Access is as small as each provider allows: drive.file reaches only files this
login created, and an App folder reaches only itself. So Drive gets its own
folder, and Dropbox files land under Apps/<your app>/.

The secrets go to GitHub over `gh` standard input. They are never printed,
never written to a file and never put on a command line.
"""
from __future__ import annotations

import argparse
import getpass
import json
import secrets
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ch1_youtube_oauth_consent as consent  # noqa: E402
from scripts import one_roof_cloud_sync as cs  # noqa: E402

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
DRIVE_FOLDER = "KHATTRI-EMPIRE-ONE-ROOF-AUTO-SYNC"
FOLDER_TYPE = "application/vnd.google-apps.folder"
DROPBOX_AUTHORIZE = "https://www.dropbox.com/oauth2/authorize"
# What each login is stored as on GitHub, in the order the functions return it.
STORED_AS = {"drive": ("GOOGLE_DRIVE_SA_JSON", "GOOGLE_DRIVE_FOLDER_ID"),
             "dropbox": ("DROPBOX_TOKEN",)}


class SetupError(Exception):
    """A reason the owner can act on. Never carries a secret."""


def _json(url: str, data: bytes | None, headers: dict[str, str], what: str) -> dict:
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        raise SetupError(f"{what} was refused (HTTP {exc.code})") from None
    except (OSError, ValueError) as exc:
        raise SetupError(f"{what} failed ({type(exc).__name__})") from None


def _exchange(url: str, form: dict[str, str]) -> dict:
    doc = _json(url, urllib.parse.urlencode({"grant_type": "authorization_code", **form}).encode(),
                {"Content-Type": "application/x-www-form-urlencoded"}, "Token exchange")
    if not doc.get("refresh_token") or not doc.get("access_token"):
        raise SetupError("the provider returned no refresh token; remove the app's access and retry")
    if doc.get("refresh_token_expires_in"):
        raise SetupError('this login would expire: press "Publish app" on the consent screen, then retry')
    return doc


def _drive_folder(access_token: str) -> str:
    """Reuse the folder from an earlier setup run, otherwise create it."""
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    query = urllib.parse.urlencode({
        "q": f"name = '{DRIVE_FOLDER}' and mimeType = '{FOLDER_TYPE}' and trashed = false",
        "fields": "files(id)"})
    found = _json(f"{cs.DRIVE_FILES}?{query}", None, headers, "Folder lookup").get("files") or []
    folder = found[0] if found else _json(
        f"{cs.DRIVE_FILES}?fields=id",
        json.dumps({"name": DRIVE_FOLDER, "mimeType": FOLDER_TYPE}).encode(),
        headers, "Folder creation")
    return folder["id"]


def drive_login() -> tuple[str, ...]:
    client_id = input("Google OAuth client id: ").strip()
    client_secret = getpass.getpass("Google OAuth client secret (hidden): ").strip()
    state = secrets.token_urlsafe(24)
    catcher = consent._CodeCatcher
    catcher.expected_state, catcher.received_code = state, None
    with HTTPServer(("127.0.0.1", consent.REDIRECT_PORT), catcher) as server:
        _open(consent.AUTH_ENDPOINT + "?" + urllib.parse.urlencode({
            "client_id": client_id, "redirect_uri": consent.REDIRECT_URI,
            "response_type": "code", "scope": DRIVE_SCOPE, "access_type": "offline",
            "prompt": "consent", "state": state}))
        while catcher.received_code is None:
            server.handle_request()
    doc = _exchange(cs.TOKEN_URL, {
        "code": catcher.received_code, "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": consent.REDIRECT_URI})
    return (json.dumps({"type": "authorized_user", "client_id": client_id,
                        "client_secret": client_secret, "refresh_token": doc["refresh_token"]}),
            _drive_folder(doc["access_token"]))


def dropbox_login() -> tuple[str, ...]:
    app_key = input("Dropbox app key: ").strip()
    app_secret = getpass.getpass("Dropbox app secret (hidden): ").strip()
    _open(DROPBOX_AUTHORIZE + "?" + urllib.parse.urlencode({
        "client_id": app_key, "response_type": "code", "token_access_type": "offline"}))
    code = getpass.getpass("Paste the code Dropbox shows (hidden): ").strip()
    doc = _exchange(cs.DROPBOX_TOKEN_URL,
                    {"code": code, "client_id": app_key, "client_secret": app_secret})
    return (json.dumps({"app_key": app_key, "app_secret": app_secret,
                        "refresh_token": doc["refresh_token"]}),)


def _open(url: str) -> None:
    print("Opening your browser. If nothing opens, paste this link into it:\n" + url)
    webbrowser.open(url)


def _gh(gh: str, *args: str, value: str | None = None) -> bool:
    return subprocess.run([gh, *args], input=value, text=True,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("provider", choices=("drive", "dropbox"))
    provider = ap.parse_args(argv).provider
    try:
        gh = shutil.which("gh")
        if not gh or not _gh(gh, "auth", "status"):
            raise SetupError("install the GitHub CLI and run `gh auth login` first")
        login = drive_login() if provider == "drive" else dropbox_login()
        for position, name in enumerate(STORED_AS[provider]):
            if not _gh(gh, "secret", "set", name, "--repo", consent.DEFAULT_REPO,
                       value=login[position]):
                raise SetupError(f"GitHub refused {name}; log in to gh as the repository owner")
            print(f"{name} saved on GitHub.")
    except SetupError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 1
    print(f"Now prove it: gh workflow run one-roof-{provider}-sync.yml --repo {consent.DEFAULT_REPO}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
