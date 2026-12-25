#!/usr/bin/env python3
"""Five A/V reviews and five quality gates on one exact video, without the owner.

  python3 scripts/av_auto_review.py VIDEO --lane ch3 --draft DRAFT.json

1. The whole file is decoded and measured (av_full_video_review_gate).
2. The whole video, picture and sound, is given to a free Gemini model five
   times: picture, sound, story, reference_match, outsider. Each call is blind:
   it is told neither the maker, the score, nor what the other calls said.
3. One control clip (a still picture without sound) goes in first. A model that
   passes it is not looking: it is dropped for this video and the next free
   model must catch the clip instead. Only a model that caught it may review.
   The small Lite models look first. Their pass stays "provisional" and does not
   count until a full Flash model passes that view too; their fail counts at once.
4. Five quality gates run on the same file: technical, audio, checklist,
   premium grade, language/draft.

Every receipt carries the video's SHA-256. A new file needs new receipts.

Limits, written into the result: the five views are five separate calls to one
model family, not five people. "reference_match" compares against a written
description of the reference, not against the reference video. No verdict here
publishes anything; the owner's lock stays in charge.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import av_full_video_review_gate as av  # noqa: E402
from scripts import av_review_freshness_gate as freshness  # noqa: E402
from scripts import free_llm_adapter  # noqa: E402
from scripts.empire_gate_sweep import desk, lane_of  # noqa: E402

STATE = ROOT / "state/av-auto-review.json"
RULE = 2  # raise it when old answers must not count any more; every video is then watched again
MINUTES_PER_VIDEO = 7
# Free limits count per model: about 20 calls a day for a Flash, 500 for a Lite. A Lite once
# "heard" a voice in a silent clip, so it only sorts out the weak videos; a pass needs a Flash.
# Old names are left out: Google answers 3.7-flash with 3.8 and 3.5-flash with 3.6, from the
# same 20 calls (aistudio.google.com/docs/deprecations, 2026-12-24).
MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash")
FLASH = tuple(m for m in MODELS if "lite" not in m)
MAX_BYTES = 13_000_000  # inline requests stop at 20 MB, base64 adds a third
CHANNEL = {"ch1": "CH1", "ch1_short": "CH1", "ch2": "CH2", "ch3": "CH3",
           "instagram": "Instagram", "facebook": "Facebook"}
LANGUAGE_CHANNEL = {"instagram": "IG", "facebook": "FB"}
# The owner's own direction per channel (docs/OWNER-MASTER-DIRECTION.md).
BRIEF = {
    "ch1": "English dark-psychology cinematic storytelling in the feel of MEMORIA; moving picture, no photo slideshow.",
    "ch2": "Hindi/Hinglish comedy animation with the feel of Hard Toonz; real character movement and lip sync.",
    "ch3": "Starlit Beyond Orbit: dreamy, mysterious, cinematic space story. NASA name, logo or footage is banned.",
    "instagram": "Memory Flix: dialogue inside the scene plus music. Narration (a voice-over telling the story) is banned.",
    "facebook": "Toonbaazi native cut: Hard Toonz feel, character comedy, vertical.",
}
BRIEF["ch1_short"] = BRIEF["ch1"]
QUESTIONS = {
    "picture": "Judge only the picture: broken faces or hands, wrong objects, frozen or repeated shots, photo "
               "slideshow or plain zoom-pan, flicker, unreadable or cut-off text, watermark.",
    "sound": "Judge only the sound: missing or robotic voice, mumbled or cut words, voice buried by music, clicks, "
             "sudden loudness jumps, long silence, sound that does not fit the picture. Quote the first words you hear.",
    "story": "Judge only the story: does the first three seconds hook, is each step clear, is there a payoff, does "
             "anything contradict or stop abruptly? Retell the video in one sentence inside your finding.",
    "reference_match": "Judge only whether the video matches this channel brief and breaks none of its bans.",
    "outsider": "You are an ordinary viewer who knows nothing about the channel. Would you keep watching to the end? "
                "Name the exact moment you would leave, or why you would stay.",
}
SYSTEM = ("You are a strict reviewer. Watch and listen to the complete video. Most weak videos should fail. Never guess: "
          "if you cannot see or hear something, say so and fail it. Answer with one JSON object only, first what "
          "you observed, then the verdict: "
          '{"moves":"what moves in the picture, or nothing","hears":"first sound or words you hear, or nothing",'
          '"verdict":"pass"|"fail","sure":true|false,"finding":"2-4 sentences with what you saw or heard",'
          '"timestamps":[total seconds as numbers; 1:18 is 78],"fix":"most useful repair, or empty"}')


def ffmpeg(*args: str) -> None:
    subprocess.run([av._ffmpeg(), "-v", "error", "-y", *args], check=True, timeout=900)


def small_copy(video: Path, out: Path) -> Path:
    """Complete length, picture and sound, small enough for one request."""
    for width, crf in ((720, 24), (640, 29), (480, 33), (360, 37)):
        ffmpeg("-i", str(video), "-vf", f"scale={width}:-2,fps=10", "-c:v", "libx264", "-crf", str(crf),
               "-preset", "veryfast", "-c:a", "aac", "-b:a", "48k", "-ac", "1", str(out))
        if out.stat().st_size <= MAX_BYTES:
            return out
    raise ValueError("video_too_long_for_free_review")


def control_clip(video: Path, out: Path) -> Path:
    """A deliberately bad clip: one still frame for eight seconds, no sound."""
    still = out.with_suffix(".png")
    ffmpeg("-i", str(video), "-frames:v", "1", "-vf", "scale=360:-2", str(still))
    ffmpeg("-loop", "1", "-i", str(still), "-t", "8", "-r", "10", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out))
    return out


def ask_gemini(clip: Path, question: str, seconds: float, model: str) -> dict[str, Any]:
    """One try. The caller moves on to the next model instead of waiting here."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY missing")
    config: dict[str, Any] = {"temperature": 0.2, "responseMimeType": "application/json", "maxOutputTokens": 4000}
    if seconds > 90:
        config["mediaResolution"] = "MEDIA_RESOLUTION_LOW"
    body = json.dumps({
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [
            {"inlineData": {"mimeType": "video/mp4", "data": base64.b64encode(clip.read_bytes()).decode()}},
            {"text": question}]}],
        "generationConfig": config}).encode()
    provider = next(p for p in free_llm_adapter.PROVIDERS if p["id"] == "gemini")
    request = urllib.request.Request(
        provider["url"].format(model=model), data=body, method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(request, timeout=45 if seconds < 10 else 150) as response:
            text = free_llm_adapter._extract_gemini(json.loads(response.read().decode("utf-8")))
        answer = json.loads(re.sub(r"^```(?:json)?|```$", "", text.strip()).strip())
    except urllib.error.HTTPError as exc:
        # Google names the limit that was hit. A minute's limit is over in a minute, a day's is not.
        daily = exc.code == 429 and "PerDay" in exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"{model}: http_{exc.code}{' day limit' if daily else ''}") from None
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"{model}: {type(exc).__name__}") from None
    if isinstance(answer, list) and answer:
        answer = answer[0]
    if not isinstance(answer, dict):
        raise RuntimeError(f"{model}: not an object")
    return dict(answer, model=model)


def clean_view(answer: dict[str, Any], seconds: float) -> dict[str, Any]:
    """An unsure pass, or one that points outside the video, is not a pass."""
    finding = str(answer.get("finding") or "").strip()
    stamps = [float(t) for t in answer.get("timestamps") or [] if isinstance(t, (int, float))]
    verdict = "pass" if answer.get("verdict") == "pass" else "fail"
    if verdict == "pass" and answer.get("sure") is not True:
        verdict, finding = "unsure", "Reviewer was not sure. " + finding
    if verdict == "pass" and "lite" in str(answer.get("model")):
        verdict = "provisional"  # on 2026-12-24 a Lite passed a video that a Flash had failed
    if any(t < 0 or t > seconds + 1 for t in stamps):
        verdict, finding = "unsure", "Reviewer named a moment outside the video. " + finding
    return {"verdict": verdict, "finding": finding[:900], "timestamps": stamps[:12],
            "fix": str(answer.get("fix") or "")[:400], "model": answer.get("model")}


def settled(view: Any) -> bool:
    """A verdict that needs no second look."""
    view = view if isinstance(view, dict) else {}
    return view.get("verdict") in ("fail", "unsure") or (
        view.get("verdict") == "pass" and "lite" not in str(view.get("model")))


RESTING: dict[str, float] = {}  # model -> when to try it again; shared by the videos of one run


def five_views(video: Path, lane: str, seconds: float,
               ask: Callable[[Path, str, float, str], dict[str, Any]] = ask_gemini,
               known: dict[str, Any] | None = None, refused: bool = False) -> dict[str, Any]:
    """``known`` holds the views an earlier, interrupted review of the same file finished.

    A video that is already refused, by a quality gate or by one view, gets no Flash:
    those few calls belong to the videos that can still pass.
    """
    stop = time.monotonic() + MINUTES_PER_VIDEO * 60
    trusted: set[str] = set()
    fooled: dict[str, dict[str, str]] = {}
    silent: dict[str, str] = {}

    def catches(model: str, control: Path) -> bool:
        """Every model gets one look at the bad clip. Passing it ends its part in this review."""
        if model in trusted:
            return True
        answer = ask(control, f"{QUESTIONS['picture']} {QUESTIONS['sound']}", 8, model)
        if answer.get("verdict") == "fail":
            trusted.add(model)
            return True
        fooled[model] = {"model": model, "moves": str(answer.get("moves") or "")[:200],
                         "hears": str(answer.get("hears") or "")[:200],
                         "finding": str(answer.get("finding") or "")[:300]}
        return False

    def answer_from_any(clip: Path, control: Path, question: str, models: tuple[str, ...]) -> dict[str, Any] | None:
        for round_no in range(3):
            for model in sorted(models, key=lambda m: m not in trusted):
                if time.monotonic() >= stop:
                    return None
                if model in fooled or RESTING.get(model, 0) > time.monotonic():
                    continue
                try:
                    if catches(model, control):
                        return ask(clip, question, seconds, model)
                except RuntimeError as exc:  # busy, out of quota or gone: ask the next one now
                    silent[model] = str(exc)[:80]
                    gone = any(word in str(exc) for word in ("http_404", "day limit", "TimeoutError"))
                    RESTING[model] = time.monotonic() + (1800 if gone else 60)
            # Wait only for a model that will be back within this review.
            back = [RESTING.get(m, 0) for m in models if m not in fooled and RESTING.get(m, 0) < stop]
            if round_no == 2 or not back or time.monotonic() + 60 >= stop:
                return None
            time.sleep(60)
        return None

    with tempfile.TemporaryDirectory() as tmp:
        control = control_clip(video, Path(tmp) / "control.mp4")
        clip = small_copy(video, Path(tmp) / "clip.mp4")
        views: dict[str, Any] = {}
        questions = {name: f"{QUESTIONS[name]} The video is {seconds:.1f} seconds long." for name in av.VIEWS}
        questions["reference_match"] += " Channel brief: " + BRIEF[lane]
        given_up = False
        for name in av.VIEWS:  # first the models with many free calls
            before = (known or {}).get(name) or {}
            if settled(before) or before.get("verdict") in ("pass", "provisional"):
                views[name] = before if settled(before) else dict(before, verdict="provisional")
                continue
            answer = None if given_up else answer_from_any(
                clip, control, questions[name], tuple(m for m in MODELS if m not in FLASH) if refused else MODELS)
            given_up = answer is None
            views[name] = clean_view(answer, seconds) if answer else {
                "verdict": "not_done", "finding": ("No trusted free model answered. " + ", ".join(silent.values()))[:300]}
        for name in av.VIEWS:  # then a Flash, only while the video can still pass
            refused = refused or any(v["verdict"] in ("fail", "unsure") for v in views.values())
            if refused or settled(views[name]) or views[name]["verdict"] != "provisional":
                continue
            answer = answer_from_any(clip, control, questions[name], FLASH)
            if answer is None:
                break
            views[name] = clean_view(answer, seconds)
    finished = [n for n, v in views.items() if v["verdict"] != "not_done"]
    final = [n for n in finished if settled(views[n])]
    row = {"fooled_models": list(fooled.values()), "views": views}
    if len(final) == len(av.VIEWS):
        return {"state": "DONE", **row}
    if not finished and fooled and not trusted:
        return {**row, "state": "REVIEWER_NOT_TRUSTED", "views": {},
                "why": "Every model that answered passed a still picture without sound. No answer: "
                       + (", ".join(silent.values()) or "none")}
    return {**row, "state": "INCOMPLETE",
            "why": f"{len(finished)}/5 views done, {len(final)} settled; "
                   + ("already refused, so no Flash is spent on it. " if refused else "the next run carries on. ")
                   + ", ".join(silent.values())}


def _script(args: list[str]) -> tuple[int, dict[str, Any]]:
    env = {k: v for k, v in os.environ.items() if "KEY" not in k and "TOKEN" not in k}
    done = subprocess.run([sys.executable, *args], cwd=ROOT, env=dict(env, PYTHONPATH=str(ROOT)),
                          capture_output=True, text=True, errors="replace", timeout=600)
    try:
        doc = json.loads(done.stdout[done.stdout.index("{"):])
    except ValueError:
        doc = {"failures": [(done.stderr.strip() or done.stdout.strip() or "no report").splitlines()[-1][:300]]}
    return done.returncode, doc


def _reasons(doc: dict[str, Any]) -> list[str]:
    if isinstance(doc.get("breakdown"), list):
        return [str(b.get("criterion")) for b in doc["breakdown"] if not b.get("passed")]
    if isinstance(doc.get("fields"), list):
        return [str(f.get("reason")) for f in doc["fields"] if f.get("decision") != "PASS"]
    rows = doc.get("points") or doc.get("checks") or doc.get("results")
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        return [str(r.get("point") or r.get("name") or r.get("check") or r.get("id")) for r in rows
                if not (r.get("ok") or r.get("passed"))]
    return [str(f) for f in (doc.get("failures") or doc.get("reasons") or [])]


MEASURED_HERE = {"technical_render_qc", "audio_stream_mastered"}


def producer_grade(stem: str, path: Path = ROOT / "state" / "premium-audit.json") -> str | None:
    """When the producer's own premium gate last passed this render at 100, if it did."""
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))["entries"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    mine = [r for r in rows if r.get("subject") == stem]
    return mine[-1].get("graded_at_utc") if mine and mine[-1].get("ok") is True else None


def quality_gates(video: Path, lane: str, draft: Path | None, machine: list[str]) -> dict[str, Any]:
    channel = CHANNEL[lane]
    gates: dict[str, Any] = {"technical": {"ok": not machine, "reasons": machine}}
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "voice.wav"
        try:
            ffmpeg("-i", str(video), "-vn", "-ac", "1", "-ar", "24000", str(wav))
            code, doc = _script(["scripts/audio_intelligibility_gate.py", str(wav)])
            gates["audio"] = {"ok": code == 0, "reasons": _reasons(doc)}
        except subprocess.CalledProcessError:
            gates["audio"] = {"ok": False, "reasons": ["no_audio_track"]}
        code, doc = _script(["scripts/final_output_checklist.py", str(video), "--channel", channel, "--json"])
        # The closed publish lock is not a fault of the video.
        reasons = [r for r in _reasons(doc) if "owner_publish_lock" not in r]
        gates["checklist"] = {"ok": not reasons and (code == 0 or bool(_reasons(doc))), "reasons": reasons}
        size = av.measure(video)["size"] or [0, 0]
        words = json.loads(draft.read_text(encoding="utf-8")) if draft else {}
        extra = Path(tmp) / "extra.json"
        extra.write_text(json.dumps({**words, "size": size, "description": words.get("caption"),
                                     "orientation": "vertical" if size[1] > size[0] else "landscape",
                                     "kind": "short" if size[1] > size[0] else "long"}), encoding="utf-8")
        premium = ["scripts/empire_premium_grade_gate.py", "--channel", channel, "--video", str(video),
                   "--extra-json", str(extra)]
        code, doc = _script(premium + (["--draft", str(draft)] if draft else []))
        gates["premium"] = {"ok": code == 0, "score": doc.get("score"), "reasons": _reasons(doc)}
        seen = producer_grade(video.stem) if code else None
        if seen:
            # Prompts and caption timing exist only while the producer runs. It
            # graded this same render, so only what can be measured here stays open.
            gates["premium"]["reasons"] = [r for r in gates["premium"]["reasons"] if r in MEASURED_HERE]
            gates["premium"].update(ok=not gates["premium"]["reasons"], producer_graded_at_utc=seen)
        if draft:
            data = words
            words = {k: v for k, v in data.items() if k in ("title", "hook", "caption", "description") and isinstance(v, str)}
            code, doc = _script(["scripts/language_reason_gate.py", "--channel",
                                 LANGUAGE_CHANNEL.get(lane, channel), "--json", json.dumps(words, ensure_ascii=False)]
                                + (["--story-language", data["story_language"]] if data.get("story_language") else []))
            gates["language"] = {"ok": code == 0, "reasons": _reasons(doc)}
        else:
            gates["language"] = {"ok": False, "reasons": ["no draft with title and words was found for this video"]}
    return gates


def review(video: Path, lane: str, draft: Path | None = None,
           ask: Callable[[Path, str, float, str], dict[str, Any]] = ask_gemini,
           earlier: dict[str, Any] | None = None) -> dict[str, Any]:
    first = av.evaluate(video, lane)
    gates = quality_gates(video, lane, draft, first["machine_failures"])
    try:
        # The same bytes were already watched: keep those five answers, spend no quota.
        if earlier and all(settled((earlier.get("views") or {}).get(name)) for name in av.VIEWS):
            seen = {"state": "DONE", "views": earlier["views"], "fooled_models": earlier.get("fooled_models", [])}
        else:
            seen = five_views(video, lane, first["measured"]["seconds"], ask, (earlier or {}).get("views"),
                              refused=not all(g["ok"] for g in gates.values()))
    except (RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        seen = {"state": "NOT_DONE", "views": {}, "why": str(exc)[:300]}
    viewing = av.review_failures({"video_sha256": first["video_sha256"], "views": seen["views"]}, first["video_sha256"])
    passed_views = sum(v["verdict"] == "pass" for v in seen["views"].values())
    ok = seen["state"] == "DONE" and not viewing and all(g["ok"] for g in gates.values())
    return {
        "lane": lane, "video": video.name, "video_sha256": first["video_sha256"],
        "reviewed_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "review_rule": RULE, "ok": ok, "review_state": seen["state"], "review_note": seen.get("why"),
        "fooled_models": seen.get("fooled_models", []),
        "views_passed": passed_views, "views": seen["views"],
        "gates_passed": sum(g["ok"] for g in gates.values()), "quality_gates": gates,
        "measured": first["measured"], **desk(lane_of(lane)), "publish_authorized": False,
    }


def _portrait(video: Path) -> bool:
    size = av.measure(video)["size"] or [0, 1]
    return size[1] > size[0]


def pick(folder: Path, lane: str) -> list[tuple[str, Path, Path | None]]:
    """The finished videos in one producer artifact, with the words made for them."""
    videos = sorted((p for p in folder.rglob("*.mp4") if p.stat().st_size > 10_000),
                    key=lambda p: p.stat().st_size, reverse=True)
    drafts = []
    for path in sorted(folder.rglob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and isinstance(doc.get("title"), str) and (doc.get("hook") or doc.get("caption")
                                                                            or doc.get("description")):
            drafts.append(path)

    def words(video: Path) -> Path | None:
        near = [d for d in drafts if d.stem in video.stem or video.stem in d.stem]
        return (near or [d for d in drafts if d.parent == video.parent] or (drafts if len(videos) == 1 else []) or [None])[0]

    if lane != "ch1":
        return [(lane, v, words(v)) for v in videos[:1]]
    picked = {}
    for video in videos:
        picked.setdefault("ch1_short" if _portrait(video) else "ch1", video)
    return [(name, video, words(video)) for name, video in sorted(picked.items())]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video", type=Path, help="a video, or the folder of a downloaded producer artifact")
    ap.add_argument("--lane", choices=sorted(CHANNEL), required=True)
    ap.add_argument("--draft", type=Path)
    ap.add_argument("--state", type=Path, default=STATE)
    args = ap.parse_args()
    if args.video.is_dir():
        found = pick(args.video, args.lane)
        print(f"{args.lane}: {len(found)} video(s) picked: {[(n, v.name, d and d.name) for n, v, d in found]}")
        for name, video, draft in found:
            one(video, name, draft or args.draft, args.state)
        return 0
    if not args.video.is_file():
        ap.error(f"video not found: {args.video}")
    one(args.video, args.lane, args.draft, args.state)
    return 0


def one(video: Path, lane: str, draft: Path | None, state_file: Path) -> None:
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.is_file() else {}
    old = (state.get("latest") or {}).get(lane) or {}
    same = old.get("video_sha256") == av.sha256_file(video) and old.get("review_rule") == RULE
    if same and all(settled((old.get("views") or {}).get(name)) for name in av.VIEWS):
        print(f"{lane}: this exact file was already watched; only the machine gates run again")
        row = review(video, lane, draft, earlier=old)
        row["views_reviewed_at_utc"] = old.get("views_reviewed_at_utc") or old["reviewed_at_utc"]
    elif same and old.get("review_state") in ("DONE", "INCOMPLETE"):
        print(f"{lane}: carrying on with the views that were not done")
        row = review(video, lane, draft, earlier=old)
    else:
        row = review(video, lane, draft)
    # Bind the receipt to the file the channel actually ships. On 2026-12-25
    # CH3 and Instagram receipts were about a different cut than the tracked
    # render, and a "refused" verdict on the wrong cut also stops the real file
    # from being reviewed (a refused video is given no further Flash calls).
    try:
        binding = freshness.classify(lane, row, freshness.load_config()["lanes"])
    except (OSError, ValueError, json.JSONDecodeError) as exc:  # noqa: PERF203
        binding = {"lane": lane, "verdict": "UNREADABLE",
                   "why": f"{type(exc).__name__}: {exc}"}
    row["artifact_binding"] = binding
    if binding.get("verdict") == "STALE":
        row["review_note"] = (f"WARNING stale artifact: reviewed {str(row.get('video_sha256'))[:12]} "
                              f"but the tracked render is {str(binding.get('tracked_sha256'))[:12]}. "
                              + str(row.get("review_note") or ""))

    state = {
        "schema": "AV_AUTO_REVIEW_V1",
        "updated_at_utc": row["reviewed_at_utc"],
        "truth": "Five separate blind calls to one free model family, not five people. reference_match uses a written "
                 "description of the reference. A pass here never publishes anything.",
        "latest": {**(state.get("latest") or {}), lane: row},
    }
    state_file.write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: row[k] for k in ("lane", "video", "video_sha256", "ok", "review_state", "review_note",
                                          "views_passed", "gates_passed")}))
    print(f"  artifact binding: {row['artifact_binding'].get('verdict')} "
          f"- {row['artifact_binding'].get('why', '')}")
    for name, view in row["views"].items():
        print(f"  {name}: {view['verdict']} — {view['finding'][:220]}")
    for name, gate in row["quality_gates"].items():
        print(f"  gate {name}: {'pass' if gate['ok'] else 'FAIL'} {gate['reasons'][:4]}")


if __name__ == "__main__":
    raise SystemExit(main())
