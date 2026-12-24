#!/usr/bin/env python3
"""Facebook + Instagram login from the phone."""
import json, os, urllib.parse, urllib.request, urllib.error
G = "https://graph.facebook.com/v21.0"
def call(path, form=None, **q):
    url = f"{G}/{path}" + ("?" + urllib.parse.urlencode(q) if q else "")
    req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode() if form else None)
    try:
        with urllib.request.urlopen(req, timeout=20) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try: b = json.loads(e.read())
        except ValueError: b = {}
        return e.code, b
def err(b): e = (b or {}).get("error") or {}; return {k: e.get(k) for k in ("code", "error_subcode", "type", "message")}
aid, sec = os.environ.get("META_APP_ID", "").strip(), os.environ.get("META_APP_SECRET", "").strip()
have = {k: bool(os.environ.get(k, "").strip()) for k in ("META_APP_ID","META_APP_SECRET","META_CLIENT_TOKEN","FB_PAGE_ID","IG_BUSINESS_ACCOUNT_ID","FB_PAGE_ACCESS_TOKEN","IG_GRAPH_ACCESS_TOKEN","GH_SECRETS_SYNC_TOKEN")}
print("::notice title=have::" + json.dumps(have))
print("::notice title=same_token::" + str(os.environ.get("FB_PAGE_ACCESS_TOKEN") == os.environ.get("IG_GRAPH_ACCESS_TOKEN")) + " kinds " + os.environ.get("FB_PAGE_ACCESS_TOKEN","")[:3] + " " + os.environ.get("IG_GRAPH_ACCESS_TOKEN","")[:3])
if aid and sec:
    app = f"{aid}|{sec}"
    s, b = call(aid, fields="id,name,category,link,app_domains", access_token=app); print("::notice title=app::", s, json.dumps(b if s == 200 else err(b)).replace(aid, "APPID"))
    for t in ("FB_PAGE_ACCESS_TOKEN", "IG_GRAPH_ACCESS_TOKEN"):
        s, b = call("debug_token", input_token=os.environ.get(t, ""), access_token=app); d = b.get("data") or {}
        print(f"::notice title=debug {t}::", s, json.dumps({k: d.get(k) for k in ("type","is_valid","scopes","expires_at","application")} if d else err(b)), "same_app", str(d.get("app_id")) == aid)
    s, b = call("device/login", form={"access_token": app, "scope": "pages_show_list"}); print("::notice title=device::", s, json.dumps({k: v for k, v in b.items() if k in ("expires_in", "interval", "verification_uri")} if s == 200 else err(b)))
else:
    for t in ("FB_PAGE_ACCESS_TOKEN", "IG_GRAPH_ACCESS_TOKEN"):
        v = os.environ.get(t, "")
        s, b = call("app", access_token=v); print("::notice title=app-from-token::", s, json.dumps(err(b)))
