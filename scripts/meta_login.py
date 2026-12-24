#!/usr/bin/env python3
"""Facebook + Instagram login from the phone. No computer, no cost, no publishing.

"Run workflow" on empire-token-lifecycle.yml with facebook_login ticked runs this:

  * a key is missing or wrong: it says which, and where it goes;
  * the saved login works: nothing to do;
  * there is no working login: the run summary shows the Allow link;
  * the address the phone landed on was pasted back: the lasting Page login goes
    straight into the GitHub secrets, after the Page and the Instagram account
    were checked against the ones this repository is bound to.

The run and its form belong to a public repository. The pasted code is useless to
anyone who sees it, because trading it needs the app secret, which only the
runner has. No code, token or app secret is ever printed.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ch1_youtube_consent_handoff as handoff  # noqa: E402

VERSION = "v27.0"
GRAPH = f"https://graph.facebook.com/{VERSION}"
DIALOG = f"https://www.facebook.com/{VERSION}/dialog/oauth"
# The owner's app "KhattriSocial". An app ID is public: every login link shows it.
APP_ID = "28378125785197386"
# Not a secret, only proof that the whole address was pasted. What stops a foreign
# login is the check of the Page and the Instagram account in page_login().
STATE = "khattri-empire"
# Nothing listens here: the phone lands on a dead page whose address holds the code.
REDIRECT = "http://localhost/"
SCOPES = ("pages_show_list", "pages_read_engagement", "pages_manage_posts",
          "instagram_basic", "instagram_content_publish")


class LoginError(Exception):
    """A reason the owner can act on. Never carries a secret."""


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _graph(path: str, **query: str) -> dict:
    url = f"{GRAPH}/{path}?{urllib.parse.urlencode(query)}"
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        try:
            error = json.loads(exc.read()).get("error") or {}
        except ValueError:
            error = {}
        # Numbers only: Facebook's own sentence can quote what was sent to it.
        raise LoginError(f"Facebook refused {path.split('/')[-1]}: http={exc.code} "
                         f"code={error.get('code')} subcode={error.get('error_subcode')}") from None
    except (OSError, ValueError) as exc:
        raise LoginError(f"Facebook did not answer: {type(exc).__name__}") from None


def _app_id() -> str:
    return _env("META_APP_ID") or APP_ID


def login_link() -> str:
    return DIALOG + "?" + urllib.parse.urlencode({
        "client_id": _app_id(), "redirect_uri": REDIRECT, "state": STATE,
        "response_type": "code", "scope": ",".join(SCOPES)})


def pasted_code(text: str) -> str:
    """Take the code from the whole address the phone landed on."""
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(text.strip()).query)
    if query.get("state") != [STATE]:
        raise LoginError("paste the whole address, from http://localhost to the end")
    code = query.get("code", [""])[0]
    if not code:
        raise LoginError("that address has no code in it: Allow was not pressed; open the link again")
    return code


def working_login() -> str | None:
    """None when both saved logins reach their own account, else the reason."""
    for token, account in (("FB_PAGE_ACCESS_TOKEN", "FB_PAGE_ID"),
                           ("IG_GRAPH_ACCESS_TOKEN", "IG_BUSINESS_ACCOUNT_ID")):
        if not _env(token) or not _env(account):
            return f"{token} or {account} is not set"
        try:
            _graph(_env(account), fields="id", access_token=_env(token))
        except LoginError as exc:
            return str(exc).replace(_env(account), account)
    return None


def page_login(code: str) -> str:
    """Trade the code for a Page login and prove it belongs to this empire."""
    app = {"client_id": _app_id(), "client_secret": _env("META_APP_SECRET")}
    short = _graph("oauth/access_token", redirect_uri=REDIRECT, code=code, **app)
    lasting = _graph("oauth/access_token", grant_type="fb_exchange_token",
                     fb_exchange_token=short["access_token"], **app)["access_token"]
    page = _graph(_env("FB_PAGE_ID"), access_token=lasting,
                  fields="id,access_token,instagram_business_account")
    if page.get("id") != _env("FB_PAGE_ID") or not page.get("access_token"):
        raise LoginError("this Facebook account does not manage the empire Page; "
                         "log in with the Page's own account and tick the Page")
    if (page.get("instagram_business_account") or {}).get("id") != _env("IG_BUSINESS_ACCOUNT_ID"):
        raise LoginError("the Page is not linked to the empire Instagram account, or Instagram was not ticked")
    info = _graph("debug_token", input_token=page["access_token"],
                  access_token=f"{app['client_id']}|{app['client_secret']}").get("data") or {}
    missing = sorted(set(SCOPES) - set(info.get("scopes") or ()))
    if missing:
        raise LoginError("these permissions were not ticked: " + ", ".join(missing))
    if info.get("expires_at") != 0:
        raise LoginError("Facebook gave a login that runs out, so it was not saved; open the link again")
    return page["access_token"]


def _say(level: str, title: str, steps: tuple[str, ...]) -> None:
    print(f"::{level} title={title}::" + " | ".join(steps))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write(f"### {title}\n\n" + "\n".join(f"{n}. {s}" for n, s in enumerate(steps, 1)) + "\n")


def _pasted() -> str:
    # From the event file, never from env or a command line, where a run would show it.
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        return str((event.get("inputs") or {}).get("facebook_address") or "").strip()
    except (KeyError, OSError, ValueError):
        return ""


def main() -> int:
    repo = _env("GITHUB_REPOSITORY")
    missing = [n for n in ("META_APP_SECRET", "FB_PAGE_ID",
                           "IG_BUSINESS_ACCOUNT_ID", "GH_SECRETS_SYNC_TOKEN") if not _env(n)]
    if missing:
        _say("error", "Facebook login: key missing", (
            f"https://developers.facebook.com/apps/{_app_id()}/settings/basic/ kholo, App secret ke paas Show dabao, copy karo",
            f"https://github.com/{repo}/settings/secrets/actions/new par ye naam se save karo: " + ", ".join(missing),
            "Yahi workflow dobara Run karo, facebook_login tick, Allow link yahin aayega"))
        return 1
    try:
        _graph("oauth/access_token", client_id=_app_id(),
               client_secret=_env("META_APP_SECRET"), grant_type="client_credentials")
    except LoginError as exc:
        _say("error", "Facebook login: key refused",
             (str(exc), f"META_APP_SECRET app {_app_id()} ka hona chahiye"))
        return 1
    if os.environ.get("GITHUB_REF_NAME") != "main":  # probe
        import re
        app = f"{_app_id()}|{_env('META_APP_SECRET')}"
        def say(name, exc):
            e = json.loads(exc.read()).get("error") or {}
            print("::warning title=probe::", name, exc.code, e.get("code"), re.sub(r"\\|?[0-9a-f]{16,}", "x", str(e.get("message")))[:300])
        token = ""
        for name in ("client_token", "sdk_client_token", "id,name,category"):
            try:
                got = json.loads(urllib.request.urlopen(f"{GRAPH}/{_app_id()}?" + urllib.parse.urlencode({"fields": name, "access_token": app}), timeout=20).read())
                print("::notice title=probe::", name, sorted(got))
                token = token or got.get("client_token") or got.get("sdk_client_token") or ""
            except urllib.error.HTTPError as exc:
                say(name, exc)
        if token:
            print("::add-mask::" + token)
        for label, value in (("real", token), ("made up", "0" * 32)):
            body = urllib.parse.urlencode({"access_token": f"{_app_id()}|{value}", "scope": ",".join(SCOPES)}).encode()
            try:
                got = json.loads(urllib.request.urlopen(f"{GRAPH}/device/login", body, timeout=20).read())
                print("::notice title=probe:: device", label, sorted(got), got.get("expires_in"))
            except urllib.error.HTTPError as exc:
                say("device " + label, exc)
        return 0
    text = _pasted()
    if not text:
        problem = working_login()
        if problem is None:
            _say("notice", "Facebook login", ("Saved login chal raha hai, kuch karna nahi",))
            return 0
        _say("error", "Facebook login: Allow dabao", (
            login_link(), "Page aur Instagram dono tick karke Allow dabao",
            "Page khulega nahi, ye sahi hai: address bar ka poora address copy karo",
            "Yahi workflow Run karo, facebook_login tick, address paste", f"Wajah: {problem}"))
        return 1
    try:
        login = page_login(pasted_code(text))
        for name in ("FB_PAGE_ACCESS_TOKEN", "IG_GRAPH_ACCESS_TOKEN"):
            if not handoff.store_refresh_token(login, name):
                raise LoginError(f"GitHub refused to save {name}; check GH_SECRETS_SYNC_TOKEN")
    except LoginError as exc:
        _say("error", "Facebook login: nahi bana", (str(exc),))
        return 1
    _say("notice", "Facebook login: ban gaya", ("Facebook aur Instagram ka lasting login save ho gaya",))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        import traceback
        print("::error title=probe::", type(exc).__name__, [f.lineno for f in traceback.extract_tb(exc.__traceback__)])
        raise SystemExit(1)
