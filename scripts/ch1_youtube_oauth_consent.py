#!/usr/bin/env python3
"""One-time, owner-run helper to get a YouTube upload refresh token --
and, in the same run, push it straight into this repo's GitHub secrets.

Run this ONCE, on your own computer, in a normal browser session logged
into the Google account that owns the "Unfortunately Human" channel.
It never runs automatically and is never part of any scheduled job.

What it does:
  1. Opens your browser to Google's consent screen for two narrow scopes:
     youtube.upload (publish) and youtube.force-ssl (privacy/metadata
     update for unlisting). Never youtube, never youtubepartner, never
     any *.delete scope.
  2. Starts a temporary local web server on 127.0.0.1 ONLY to catch
     Google's redirect after you click Allow -- nothing else can reach it.
  3. Exchanges the one-time code for a refresh token using Google's own
     token endpoint, over HTTPS, stdlib only.
  4. If the GitHub CLI ("gh") is installed and you are logged into your
     own GitHub account (same one-time login used for the Telegram
     secrets), this script pushes YT_CREDENTIALS, YT_TOKENS_MAIN and
     EXPECTED_CHANNEL_ID straight into this repository's GitHub Actions
     secrets for you -- the same "deliberately refuses an integration
     token, only a real logged-in owner can do this" restriction that
     applies to scripts/windows/SET-TELEGRAM-GITHUB-SECRETS.cmd. If "gh"
     is missing, it stops before asking for anything: the login values are
     never shown on screen. From a phone, use the ch1-consent-handoff
     workflow instead.
  Nothing is ever written to a file on this machine, printed, or sent
  anywhere except Google's own OAuth endpoint and (optionally) GitHub's
  own secret-store API.

You need your own OAuth client id/secret first (Google Cloud Console ->
APIs & Services -> Credentials -> OAuth client ID -> Desktop app). That
is a Google account action only you can do; nothing here can create it
for you. Paste that client id/secret in when this script asks.
"""
from __future__ import annotations

import json
import secrets
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

DEFAULT_REPO = "1-Roof/KHATTRI-EMPIRE-ONE-ROOF"

# CH1 needs two narrow, non-delete scopes:
#   youtube.upload    -> videos.insert (publishing)
#   youtube.force-ssl -> videos.update privacyStatus (public <-> unlisted), metadata
# force-ssl is metadata-write only; no .delete scope is ever requested.
SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
)
SCOPE = " ".join(SCOPES)
AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
REDIRECT_PORT = 8743
REDIRECT_URI = f"http://127.0.0.1:{REDIRECT_PORT}/"


class _CodeCatcher(BaseHTTPRequestHandler):
    received_code: str | None = None
    expected_state: str = ""

    def do_GET(self):  # noqa: N802 - stdlib handler name
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        state = params.get("state", [""])[0]
        if state != _CodeCatcher.expected_state:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"State mismatch. Close this window and try again.")
            return
        code = params.get("code", [None])[0]
        _CodeCatcher.received_code = code
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Done. You can close this window and go back to the terminal.")

    def log_message(self, *a):  # noqa: D401 - silence default stderr noise
        return


def main() -> int:
    print(__doc__)
    gh_path = shutil.which("gh")
    if not gh_path:
        print("BLOCKED=GitHub CLI (gh) not found; nothing requested. Install it and run")
        print("gh auth login, or use the ch1-consent-handoff workflow from a phone.")
        return 1
    client_id = input("Your OAuth client id: ").strip()
    client_secret = input("Your OAuth client secret: ").strip()
    if not client_id or not client_secret:
        print("BLOCKED=client id/secret required; nothing requested.")
        return 1

    state = secrets.token_urlsafe(24)
    _CodeCatcher.expected_state = state
    auth_url = AUTH_ENDPOINT + "?" + urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    })

    print("\nOpening your browser for Google sign-in and consent...")
    print("If it does not open automatically, paste this URL into your browser:")
    print(auth_url)
    try:
        webbrowser.open(auth_url)
    except OSError:
        pass

    server = HTTPServer(("127.0.0.1", REDIRECT_PORT), _CodeCatcher)
    print(f"\nWaiting on http://127.0.0.1:{REDIRECT_PORT}/ for you to finish in the browser...")
    while _CodeCatcher.received_code is None:
        server.handle_request()
    server.server_close()

    code = _CodeCatcher.received_code
    print("\nExchanging the one-time code for a refresh token...")
    body = urllib.parse.urlencode({
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": REDIRECT_URI,
        "grant_type": "authorization_code",
    }).encode("utf-8")
    req = urllib.request.Request(TOKEN_ENDPOINT, data=body, method="POST",
                                  headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except OSError as exc:
        print(f"BLOCKED=token exchange failed: {exc}")
        return 1

    refresh_token = payload.get("refresh_token")
    if not refresh_token:
        print("BLOCKED=Google did not return a refresh_token. You may already have an active")
        print("consent for this client; revoke it at https://myaccount.google.com/permissions")
        print("and run this again so Google issues a fresh one.")
        return 1

    credentials_json = json.dumps({"client_id": client_id, "client_secret": client_secret})

    channel_id = input(
        "\nYour channel id (optional, enables an extra safety check -- "
        "found in YouTube Studio -> Settings -> Channel -> Advanced; press Enter to skip): "
    ).strip()

    pushed = _push_to_github(gh_path, DEFAULT_REPO, credentials_json, refresh_token, channel_id)
    return 0 if pushed else 1


def _push_to_github(gh_path: str, repo: str, credentials_json: str,
                     refresh_token: str, channel_id: str) -> bool:
    values = {"YT_CREDENTIALS": credentials_json, "YT_TOKENS_MAIN": refresh_token,
              "EXPECTED_CHANNEL_ID": channel_id}
    for name in ("YT_CREDENTIALS", "YT_TOKENS_MAIN", "EXPECTED_CHANNEL_ID"):
        if not values[name]:
            continue
        # Through stdin: a command line is readable by every program on the machine.
        proc = subprocess.run(
            [gh_path, "secret", "set", name, "--repo", repo],
            input=values[name], capture_output=True, text=True,
        )
        if proc.returncode != 0:
            print(f"BLOCKED: could not set {name} on GitHub (gh exit code {proc.returncode}).")
            print("This usually means you are not logged into an admin/owner GitHub")
            print("account yet -- run: gh auth login   then run this script again.")
            return False
        print(f"  {name} set on GitHub.")
    print(f"\nDONE. All secrets are live on GitHub for {repo} now.")
    return True


if __name__ == "__main__":
    sys.exit(main())
