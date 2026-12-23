#!/usr/bin/env python3
"""Phone login for the scheduled cloud sync. No computer, no cost.

one-roof-drive-sync.yml and one-roof-dropbox-sync.yml run this before every sync:

  * the saved login works: nothing to do, the sync goes on;
  * there is no working login: the run fails and shows a link to tap;
  * "Run workflow" was given the code from that link: the lasting login goes
    straight into the GitHub secrets, and a fresh run then does the sync.

Drive reuses the Google client that already serves the YouTube logins, but asks
for drive.file alone, which reaches only files this login created. The YouTube
logins are not read or changed. Dropbox needs one free "App folder" app; its app
key is a public id and its app secret is never asked for.

The run and its form belong to a public repository, so the code must be useless
to anyone who sees it. It is: PKCE ties it to a verifier derived from a secret
that only the runner has. No code, verifier or token is ever printed.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ch1_youtube_consent_handoff as handoff  # noqa: E402
from scripts import one_roof_cloud_sync as cs  # noqa: E402

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
DROPBOX_AUTHORIZE = "https://www.dropbox.com/oauth2/authorize"
DROPBOX_CONSOLE = "https://www.dropbox.com/developers/apps/create"
STORED_AS = {"drive": "GOOGLE_DRIVE_SA_JSON", "dropbox": "DROPBOX_TOKEN"}


class SetupError(Exception):
    """A reason the owner can act on. Never carries a secret."""


def _verifier(provider: str) -> str:
    # The link and the code arrive in two separate runs, which share only secrets.
    key = os.environ.get("GH_SECRETS_SYNC_TOKEN", "").strip()
    if not key:
        raise SetupError("GH_SECRETS_SYNC_TOKEN secret is missing, so a login cannot be saved")
    digest = hmac.new(key.encode(), f"cloud-sync-login:{provider}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _google_client() -> tuple[str, str]:
    try:
        return handoff._creds_parts("YT_CREDENTIALS")
    except SystemExit as exc:
        raise SetupError(str(exc)) from None


def _enable_api_link() -> str:
    project = _google_client()[0].split("-")[0]
    return ("https://console.cloud.google.com/apis/library/drive.googleapis.com?project="
            + urllib.parse.quote(project))


def login_link(provider: str, app_key: str) -> str:
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(_verifier(provider).encode()).digest()).rstrip(b"=").decode()
    query = {"response_type": "code", "code_challenge": challenge, "code_challenge_method": "S256"}
    if provider == "dropbox":
        return DROPBOX_AUTHORIZE + "?" + urllib.parse.urlencode(
            # Named here so Dropbox refuses at once when the permission was not ticked.
            {"client_id": app_key, "token_access_type": "offline",
             "scope": "files.content.write", **query})
    return handoff.AUTH_ENDPOINT + "?" + urllib.parse.urlencode(
        {"client_id": _google_client()[0], "redirect_uri": handoff.REDIRECT_URI,
         "scope": DRIVE_SCOPE, "access_type": "offline", "prompt": "consent", **query})


def pasted_code(text: str) -> str:
    """Accept the bare code or the whole address the phone landed on."""
    text = text.strip()
    if "code=" in text:
        return urllib.parse.parse_qs(text.split("?", 1)[-1]).get("code", [""])[0].strip()
    return urllib.parse.unquote(text)


def save_login(provider: str, app_key: str, code: str) -> None:
    form = {"grant_type": "authorization_code", "code": code, "code_verifier": _verifier(provider)}
    if provider == "drive":
        client_id, client_secret = _google_client()
        form.update(client_id=client_id, client_secret=client_secret,
                    redirect_uri=handoff.REDIRECT_URI)
        login = {"type": "authorized_user", "client_id": client_id, "client_secret": client_secret}
    else:
        form["client_id"] = app_key
        login = {"app_key": app_key}
    status, body = cs._post(cs.TOKEN_URL if provider == "drive" else cs.DROPBOX_TOKEN_URL,
                            urllib.parse.urlencode(form).encode(),
                            {"Content-Type": "application/x-www-form-urlencoded"})
    if status != 200:
        raise SetupError(f"code was refused (http={status} {cs._reason_code({'reason': body.decode('utf-8', 'replace')})}); "
                         "a code works once and only for minutes, so tap the link again")
    doc = json.loads(body)
    if not doc.get("refresh_token"):
        raise SetupError("the provider returned no lasting login; tap the link again")
    if doc.get("refresh_token_expires_in"):
        raise SetupError('this login would end in days: press "Publish app" on the Google consent screen')
    login["refresh_token"] = doc["refresh_token"]
    if not handoff.store_refresh_token(json.dumps(login), STORED_AS[provider]):
        raise SetupError(f"GitHub refused to save {STORED_AS[provider]}; check GH_SECRETS_SYNC_TOKEN")
    if provider == "drive":
        folder, why = cs._drive_folder(doc["access_token"])
        if not folder:
            raise SetupError(f"login is saved, but Drive refused it ({cs._reason_code(why)}). "
                             f"Turn on the Drive API, then run again without a code: {_enable_api_link()}")


def _saved_login_problem(provider: str) -> str | None:
    saved = os.environ.get(STORED_AS[provider], "").strip()
    if not saved:
        return "login abhi bana nahi hai"
    token, why = (cs._drive_token if provider == "drive" else cs._dropbox_token)(saved)
    return None if token else f"saved login refused: http={why.get('status', 'none')} {cs._reason_code(why)}"


def _app_key(typed: str) -> str:
    """The typed key, or the one inside an older login that stopped working."""
    if typed.strip():
        return typed.strip()
    try:
        return str(json.loads(os.environ.get("DROPBOX_TOKEN", "")).get("app_key") or "")
    except (ValueError, AttributeError):
        return ""


def _say(level: str, title: str, message: str, steps: tuple[str, ...] = ()) -> None:
    print(f"::{level} title={title}::{message}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write(f"### {title}\n\n" + (message if not steps else
                      "\n".join(f"{n}. {step}" for n, step in enumerate(steps, 1))) + "\n")


def _ask_for_login(provider: str, app_key: str, problem: str) -> None:
    title = f"{provider.capitalize()} login chahiye"
    if provider == "dropbox" and not app_key:
        _say("error", title, f"{problem}. Pehle free app banao: {DROPBOX_CONSOLE}", (
            f"[Dropbox app banao]({DROPBOX_CONSOLE}): Scoped access, **App folder**, koi bhi naam.",
            "**Permissions** tab: `files.content.write` tick karo, **Submit** dabao.",
            "**Settings** tab se **App key** copy karo (App secret nahi).",
            "**Run workflow** mein `app_key` bharo. Us run mein login link milega."))
        return
    link = login_link(provider, app_key)
    if provider == "dropbox":
        steps = (f"[Dropbox login kholo]({link}) aur **Allow** dabao.",
                 "Jo code dikhe use copy karo.",
                 "**Run workflow** mein `app_key` aur `code` dono bharo.")
    else:
        steps = (f"[Drive API kholo]({_enable_api_link()}) aur **Enable** dabao. Pehle se on hai to chhod do.",
                 f"[Google login kholo]({link}), Drive wala account chuno, **Allow** dabao.",
                 "Page khulega nahi, yeh theek hai. Address bar ka **poora address** copy karo.",
                 "**Run workflow** mein `code` ki jagah use paste karo.")
    _say("error", title, f"{problem}. Link: {link}", steps)


def main(argv: list[str] | None = None) -> int:
    provider = (sys.argv[1:] if argv is None else argv)[0]
    if provider not in STORED_AS:
        raise SystemExit("usage: cloud_sync_setup.py drive|dropbox")
    # The form is read from the event file: a value placed in `env:` or in a
    # command would be printed in the public log.
    event = Path(os.environ.get("GITHUB_EVENT_PATH") or os.devnull).read_text(encoding="utf-8")
    form = (json.loads(event).get("inputs") if event else None) or {}
    app_key = _app_key(form.get("app_key") or "") if provider == "dropbox" else ""
    try:
        if (form.get("code") or "").strip():
            code = pasted_code(form["code"])
            if not code:
                raise SetupError("no code in the pasted text; copy the whole address after Allow")
            if provider == "dropbox" and not app_key:
                raise SetupError("app_key is empty; fill in both boxes")
            save_login(provider, app_key, code)
            _say("notice", f"{provider.capitalize()} login saved", "Asli sync ab naye run mein chalega.")
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
                out.write("saved=true\n")
            return 0
        problem = _saved_login_problem(provider)
        if problem is None:
            return 0
        _ask_for_login(provider, app_key, problem)
    except SetupError as exc:
        _say("error", f"{provider.capitalize()} login", str(exc))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
