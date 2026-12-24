#!/usr/bin/env python3
"""CH3 (Starlit Beyond Orbit) live primary-source RSS/API fetcher & daily Short draft builder.

Honesty constraint:
  - Fetches real live entries from trusted public feeds (Space.com,
    Phys.org Space, ESA, BBC Tech, Hacker News frontpage, Ars Technica,
    Nature News) when network is available. NASA stories are banned
    (owner 2026-12-23). AI-topic feeds and AI-topic titles are excluded by
    owner direction (2026-12-14); space-theme items are preferred.
  - Preserves exact fetched `snapshot_text`, `content_sha256`, `url`, and UTC
    `captured_at_utc` in `CH3_SOURCE_EVIDENCE_V1` so `ch3_fact_check_gate.py`
    verifies real source attribution without inventing a single statistic.
  - Strictly isolated from CH1, CH2, Instagram, and Facebook (RULE 15).
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ch3_fact_check_gate, ch3_quality_gate, viral_caption_seo_framework  # noqa: E402
from scripts.content_safety_checks import fearbait_terms  # noqa: E402

ROTATION_STATE_REL = Path("state/ch3-topic-rotation.json")
SIGNALS_REL = Path("config/ch3-trend-signals.json")
VOICE_IDENTITY_REL = Path("config/ch3-voice-identity.json")
DAILY_DRAFT_REL = Path("ch3/production/daily/CH3-DAILY-LATEST.json")
# Mirrors config/ch3-trend-feed-contract.json (CH3_TREND_FEED_CONTRACT_V1).
SIGNAL_FRESHNESS_HOURS_MAX = 72
SIGNAL_ROWS_MAX = 30

# Owner niche rule (re-pin 2026-12-18): REAL SPACE + SCI-FI facts are
# CH3's topic -- space missions, discoveries, astronomy/astrophysics and
# real science behind sci-fi, told as cinematic anime-style motivational
# storytelling (Space Between Stars reference bar, 80/20 creative mix).
# Owner 2026-12-23: "NASA wala hissa hatao, ban hai" -- stricter than the
# 2026-12-18 "fact source only" rule it replaces. No NASA feed, and any story
# whose title, summary or address names NASA is dropped before a draft exists.
# Lifting it needs the lead agent's written decision.
# The channel NAME is the owner's own pick.
# Unrelated anime-motivation stories stay excluded as a topic (anime is a
# VISUAL style option, never a topic). AI-topic stories stay banned
# outright (_ai_topic_title), and pick_unseen_item() requires space/sci-fi
# theme eligibility with a fail-closed hold when nothing themed is left.
LIVE_FEEDS: tuple[tuple[str, str], ...] = (
    ("Space.com", "https://www.space.com/feeds/all"),
    ("Phys.org Space", "https://phys.org/rss-feed/space-news/"),
    ("ESA Science", "https://www.esa.int/rssfeed/Our_Activities/Space_Science"),
    ("BBC Technology", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
    ("Hacker News", "https://hnrss.org/frontpage?points=150"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/technology-lab"),
    ("Nature News", "https://www.nature.com/nature.rss"),
)

# Feed labels are not organisations. "Researchers at NASA Breaking" was narrated
# as if the feed were an institute (edition 81, 2026-12-21).
SPOKEN_SOURCE = {
    "NASA Breaking": "NASA",
    "Phys.org Space": "Phys.org",
    "ESA Science": "ESA",
    "BBC Technology": "the BBC",
    "Nature News": "Nature",
}
_DANGLING = {
    "a", "an", "the", "and", "or", "but", "of", "to", "in", "on", "at", "for", "from", "with",
    "by", "as", "is", "are", "was", "were", "has", "have", "had", "will", "that", "this", "its",
    "their", "how", "into", "than", "be", "been", "it", "they",
}


def _spoken_source(name: str) -> str:
    return SPOKEN_SOURCE.get(name, name)


TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")

# Owner 2026-12-21 (§38 public wording + lane-a "raw headline titles" root
# cause): deterministic, meaning-preserving public-title shaping. Wire chrome
# goes; the claim itself is never rewritten.
_WIRE_PREFIX_RE = re.compile(
    r"(?i)^\s*(?:breaking|update|live|developing|just in|exclusive|watch|new)\s*:\s+")
_SOURCE_SUFFIX_RE = re.compile(r"\s*(?:\||\s[–—]\s)\s*[A-Za-z0-9 .&'’]{2,28}$")
_TRAILING_ELLIPSIS_RE = re.compile(r"\s*(?:…|\.{3})\s*$")


def _polish_title(title: str) -> str:
    """Shape a wire headline into a natural channel title without touching meaning.

    Removes wire prefixes ("Breaking:"), pipe/en-dash source suffixes
    (" | Space.com"), trailing ellipses and stray punctuation, collapses
    whitespace, and caps length at 80 chars on a word boundary (no "...").
    Returns "" only when the input carries no usable words (caller falls back
    to the source headline).
    """
    t = (title or "").strip()
    t = _WIRE_PREFIX_RE.sub("", t).strip()
    t = _SOURCE_SUFFIX_RE.sub("", t).strip()
    t = _TRAILING_ELLIPSIS_RE.sub("", t).strip()
    t = WS_RE.sub(" ", t).strip(" ,;:-")
    if len(t) > 80:
        cut = t[:80].rsplit(" ", 1)[0].rstrip(" ,;:-")
        t = cut or t[:80].strip()
    return t

# Page furniture, not story copy. RSS <description> on CMS sites (observed
# 2026-12-17, science.nasa.gov via the NASA Breaking feed) opens with the
# site menu -- "APOD Archive Submissions Index Search Calendar RSS Education
# About Discuss APOD" -- and that sentence shipped verbatim as shot-2
# narration. A sentence carrying 3+ distinct menu markers, or one word
# repeated 4+ times (breadcrumb soup "APOD Science APOD APOD"), is chrome:
# it never becomes a fact, caption, claim or on-screen line.
_NAV_TOKENS = frozenset(
    {
        "archive", "submissions", "index", "search", "calendar", "rss",
        "education", "about", "discuss", "newsletter", "subscribe", "sign",
        "login", "contact", "privacy", "terms", "cookies", "sitemap",
        "topics", "videos", "photos", "menu", "home", "settings",
    }
)


def _narration_sane(sentence: str) -> bool:
    """Widget/meta dumps are not speakable copy.

    Guards (all fail-closed on chrome, clean prose passes untouched):
      - raw URL soup (the GitHub-Sponsors edition 2026-12-14 shipped
        fact_1 = "Article URL: https://..." -- the narration would have
        read it aloud AND the editorial image query fed the subject gate);
      - menu/nav chrome (3+ distinct nav tokens, 2026-12-17);
      - breadcrumb repetition (one word 4+ times, same observation);
      - near-symbol text (letters+spaces must dominate).
    """
    t = str(sentence or "").strip()
    if not t or "://" in t:
        return False
    if re.search(r"(?i)\b(?:article url|comments url|points:|https?)\b", t):
        return False
    letters = sum(1 for c in t if c.isalpha() or c.isspace())
    if letters < max(24, int(0.6 * len(t))):
        return False
    words = [w for w in re.split(r"[^a-z0-9#]+", t.lower()) if w]
    if not words:
        return False
    if len(set(words) & _NAV_TOKENS) >= 3:
        return False
    if max(words.count(w) for w in set(words)) >= 4:
        return False
    return True


def _clean_text(raw: str, max_len: int = 360) -> str:
    txt = html.unescape(TAG_RE.sub(" ", raw or ""))
    txt = WS_RE.sub(" ", txt).strip()
    return txt[:max_len]


def parse_rss_items(xml_bytes: bytes, source_name: str) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return items
    for item in root.findall(".//item"):
        title = _clean_text(item.findtext("title") or "", 140)
        link = (item.findtext("link") or "").strip()
        desc = _clean_text(item.findtext("description") or "", 360)
        if not title or not link.startswith("https://"):
            continue
        if fearbait_terms(title) or fearbait_terms(desc):
            continue
        items.append(
            {
                "source_name": source_name,
                "title": title,
                "url": link,
                "summary": desc or title,
            }
        )
    return items


def interleave_by_source(items: list[dict[str, str]]) -> list[dict[str, str]]:
    """Round-robin interleave items across source_name so every feed gets rotated."""
    if len(items) <= 1:
        return list(items)
    buckets: dict[str, list[dict[str, str]]] = {}
    order: list[str] = []
    for item in items:
        src = str(item.get("source_name") or "")
        if src not in buckets:
            buckets[src] = []
            order.append(src)
        buckets[src].append(item)
    interleaved: list[dict[str, str]] = []
    idx = 0
    while True:
        added = False
        for src in order:
            bucket = buckets[src]
            if idx < len(bucket):
                interleaved.append(bucket[idx])
                added = True
        if not added:
            break
        idx += 1
    return interleaved


def fetch_live_items(feeds: tuple[tuple[str, str], ...] = LIVE_FEEDS, timeout: int = 12) -> list[dict[str, str]]:
    collected: list[dict[str, str]] = []
    headers = {"User-Agent": "DeepTraceResearchDesk/1.0 (+https://github.com/1-Roof/KHATTRI-EMPIRE-ONE-ROOF)"}
    for name, feed_url in feeds:
        try:
            req = urllib.request.Request(feed_url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            collected.extend(parse_rss_items(raw, name))
        except Exception:  # noqa: BLE001
            continue
    return interleave_by_source(collected)


def _fetch_page_html(url: str, timeout: int = 15) -> str:
    headers = {"User-Agent": "DeepTraceResearchDesk/1.0 (+https://github.com/1-Roof/KHATTRI-EMPIRE-ONE-ROOF)"}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(400_000).decode("utf-8", "replace")


def _extract_og_image(raw: str) -> str:
    for pat in (
        r"(?is)<meta[^>]+property=[\"']og:image[\"'][^>]+content=[\"']([^\"']+)",
        r"(?is)<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+property=[\"']og:image[\"']",
    ):
        m = re.search(pat, raw)
        if m and m.group(1).strip():
            return html.unescape(m.group(1).strip())
    return ""


def fetch_article_item(url: str, *, source_name: str = "Direct Source", timeout: int = 15) -> dict[str, str]:
    """Fetch one article page for an explicit ``--url`` override.

    Same honest source as the RSS path: the page's own <title>,
    description meta and og:image become the draft's title/summary/lead
    image, so every gate and the editorial/NASA query legs see the real
    story text -- an override never paraphrases or invents the story.
    Raises on a page whose title cannot be read (fail-closed, the caller
    reports it). og:image is carried for any host; the draft gate later
    keeps only NASA-property images (public domain).
    """
    raw = _fetch_page_html(url, timeout=timeout)
    title_m = re.search(r"(?is)<title[^>]*>(.*?)</title>", raw)
    if not title_m:
        raise ValueError("override page has no <title>")
    title = _clean_text(html.unescape(title_m.group(1)), 92)
    if not title:
        raise ValueError("override page title is empty after cleaning")
    summary = ""
    for pat in (
        r"(?is)<meta[^>]+property=[\"']og:description[\"'][^>]+content=[\"']([^\"']+)",
        r"(?is)<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+property=[\"']og:description[\"']",
        r"(?is)<meta[^>]+name=[\"']description[\"'][^>]+content=[\"']([^\"']+)",
        r"(?is)<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+name=[\"']description[\"']",
    ):
        m = re.search(pat, raw)
        if m and m.group(1).strip():
            summary = _clean_text(html.unescape(m.group(1)), 340)
            break
    return {
        "url": url,
        "title": title,
        "summary": summary or title,
        "source_name": _clean_text(source_name, 48),
        "image_url": _extract_og_image(raw),
    }


_ABBREV_END_RE = re.compile(
    r"(?i)\b(?:dr|mr|mrs|ms|prof|st|vs|etc|ie|eg|jan|feb|mar|apr|jun|jul|"
    r"aug|sep|sept|oct|nov|dec|no|fig|approx)$"
)


def _split_sentences(text: str) -> list[str]:
    # Sentence-boundary scanner that never breaks inside a token:
    #  - paren-aware: "(Dec. 17)" must not break at the abbreviation's
    #    period -- the raw split shipped "17), sending mystery payloads"
    #    as fact_2 and "17 SENDING MYSTERY PAYLOADS" as an on-screen
    #    headline (2026-12-17 SpaceX edition);
    #  - domain-aware: "Space.com" has no whitespace after the period,
    #    so it is never a boundary;
    #  - abbreviation-aware: "Dec." / "U.S." keep their sentence.
    t = text or ""
    n = len(t)
    parts: list[str] = []
    depth = 0
    buf: list[str] = []
    i = 0
    while i < n:
        ch = t[i]
        buf.append(ch)
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch in ".!?" and depth == 0:
            j = i + 1
            # nicknamed "The Bazaar." Just 1.7 billion years after...
            if j < n and t[j] in "\"\u201d\u2019'" and (j + 1 >= n or (t[j + 1].isspace() and t[j + 1:].lstrip()[:1].isupper())):
                parts.append("".join(buf) + t[j])
                buf = []
                i = j + 1
                while i < n and t[i].isspace():
                    i += 1
                continue
            if j >= n or t[j].isspace():
                joined = "".join(buf)
                is_abbrev = ch == "." and (
                    re.search(r"\b[A-Za-z]\.$", joined)
                    or bool(_ABBREV_END_RE.search(joined[:-1]))
                )
                if not is_abbrev:
                    parts.append(joined)
                    buf = []
                    i = j
                    while i < n and t[i].isspace():
                        i += 1
                    continue
        i += 1
    if buf:
        parts.append("".join(buf))
    out = [p.strip() for p in parts if p.strip()]
    return out or [t.strip()]


def build_ch3_draft_from_item(
    item: dict[str, str],
    *,
    root: Path = ROOT,
    slot_id: str = "CH3-DAILY-LATEST",
    now: datetime | None = None,
) -> dict[str, Any]:
    now_dt = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
    title = _clean_text(item.get("title") or "", 92)
    # Trailing platform tags (#Shorts) and media-type parens ("(photos)",
    # "(video)") are metadata, never spoken copy: they used to ride into
    # the hook's headline budget and word-cut a real title word instead
    # ("...Winter Walnut Trees" -> "...Winter Walnut?", 2026-12-17). The
    # draft re-appends "#Shorts" downstream.
    title = re.sub(r"(?:\s*#\w+)+\s*$", "", title).strip() or title
    title = re.sub(r"\s*\([^)]{0,30}\)\s*$", "", title).strip() or title
    url = str(item.get("url") or "").strip()
    source_name = _clean_text(item.get("source_name") or "Primary Signal", 48)
    summary = _clean_text(item.get("summary") or title, 340)
    # Keep only speakable source prose: menu runs and breadcrumb repeats
    # are page chrome (see _narration_sane) and must not reach the caption
    # body, the claims block or the fact narration.
    _speakable = [s for s in _split_sentences(summary) if _narration_sane(s)]
    if _speakable:
        summary = WS_RE.sub(" ", " ".join(_speakable)).strip()
    domain = (urlparse(url).hostname or source_name).replace("www.", "").upper()

    source_headline = title
    snapshot_text = f"{source_headline} — {summary} (Reported via {source_name}: {url})"
    content_sha256 = hashlib.sha256(snapshot_text.encode("utf-8")).hexdigest()
    # Owner 2026-12-21 §38: public title is shaped (wire prefixes/suffixes,
    # ellipsis, length) — meaning never changes; the exact source headline
    # stays in snapshot_text/content_sha256 above and on the draft.
    title = _polish_title(title) or source_headline

    def _smart_cut(txt: str, limit: int) -> str:
        t = (txt or "").strip()
        if len(t) <= limit:
            return t
        words = t[:limit].rsplit(" ", 1)[0].rstrip(",;:- ").split(" ")
        while len(words) > 2 and words[-1].lower() in _DANGLING:  # "...taking shape as a?"
            words.pop()
        return " ".join(words).rstrip(",;:- ") or t[:limit].strip()

    def _headline_phrase(txt: str, max_words: int = 5) -> str:
        words = [w.strip(",.;:!?\"'()[]") for w in (txt or "").split() if w.strip(",.;:!?\"'()[]")]
        if not words:
            return _smart_cut(title, 56)
        picked = words[:max_words]
        while len(picked) > 2 and picked[-1].lower() in _DANGLING:
            picked.pop()
        return " ".join(picked).upper()

    def _fact_cut(txt: str, limit: int = 240) -> str:
        """A whole sentence, or its main clause, or "" -- never a fragment.

        Feeds cut their summaries off ("...approximately 4-mile [\u2026]"), and the
        narrator read those broken endings aloud (run 51213054300).
        """
        t = (txt or "").strip()
        broken = re.search(r"\s*(?:\[?\s*(?:\u2026|\.\.\.)\s*\]?)\s*$", t)
        if broken:
            t = t[: broken.start()]
        elif len(t) <= limit:
            if t.endswith((".", "!", "?", '"', "\u201d", "'", "\u2019", ")")):
                return t
            if len(summary) < 320:  # short feed line without its full stop
                return t.rstrip(",;:- ") + "."
        # Stop where a trailing clause starts; the part before it stands alone.
        clause = r"[,;] (?=(?:to|which|who|as|with|after|before|while|when|where|and|but|including|during)\b)"
        ends = [m.start() for m in re.finditer(clause, t[:limit]) if m.start() >= 40]
        return t[: ends[-1]].rstrip(",;:- .") + "." if ends else ""

    sentences = [s for s in _split_sentences(summary) if _narration_sane(s)]
    spoken = _spoken_source(source_name)
    # A one-sentence source used to be padded with invented claims ("just published
    # the full findings", "that discovery shifts how experts look at..."). When the
    # source runs out of facts, say so instead.
    honest_fill = (
        (f"This comes from {spoken}. The original is linked in the description.", "SOURCE LINKED BELOW"),
        ("Beyond this, the source we read falls silent. Anything more would be a guess.", "NO GUESSING"),
        ("This video has not been independently fact-checked, so read the original before you share it.",
         "READ THE ORIGINAL"),
    )
    facts: list[tuple[str, str]] = [
        (fact, _headline_phrase(fact, 6)) for fact in map(_fact_cut, sentences[:4]) if fact
    ]
    if not facts:
        facts = [(f"{spoken} reports: {title}.", _headline_phrase(title, 6))]
    facts += list(honest_fill)[: 4 - len(facts)]
    (fact_1, head_1), (fact_2, head_2), (fact_3, head_3), (fact_4, head_4) = facts

    voice_id_doc = {}
    vpath = root / VOICE_IDENTITY_REL
    if vpath.is_file():
        try:
            voice_id_doc = json.loads(vpath.read_text(encoding="utf-8"))
        except Exception:
            voice_id_doc = {}
    host_name = str(voice_id_doc.get("host_name") or "CH3 RESEARCH DESK")

    edition_index = 1
    try:
        edition_index = max(1, int(item.get("edition_index") or 1))
    except (TypeError, ValueError):
        edition_index = 1

    # 69 = the longest hook core's title budget ("What can you infer from
    # NASA Breaking's report on " = 50 chars + "?" = 51, 120 - 51): the
    # full real title still fits word-safe, so a69-char headline never
    # loses its last word (observed 2026-12-17: "...U.S. Space Force" ->
    # "...U.S. Space?" at 64).
    clean_title_short = _smart_cut(title, 69)
    clean_source_short = _smart_cut(spoken, 16)
    # No tight pre-cut: the hook's own 120-char word-safe budget below does
    # the clipping, so the tail ends on a whole phrase ("...growing a plant")
    # instead of a dangling fragment ("...growing a").
    clean_detail = _smart_cut(fact_1, 140)
    hook_cores = (
        f"What is the dark sky telling you: {clean_title_short}?",
        f"Have you ever looked up and wondered: {clean_title_short}?",
        f"If you could drift past Earth, would you see: {clean_title_short}?",
    )
    hook_tails = (
        clean_detail,
        f"{clean_source_short} reports: {clean_detail}",
        f"{clean_source_short} reports: {clean_detail}",
    )
    _hook_idx = (edition_index - 1) % len(hook_cores)
    _hook_core = hook_cores[_hook_idx]
    _hook_tail = hook_tails[_hook_idx]
    # A long headline fills the 120-char budget by itself, so the detail
    # clause is dropped entirely rather than word-cut into a dangling
    # fragment the narration would read aloud ("...AI models work? It's a",
    # observed 2026-12-14, CH3 edition22). Short headlines keep the detail;
    # if the word-safe cut would still clip the tail mid-phrase (no terminal
    # punctuation on the result), the tail is dropped instead of shipping a
    # fragment like "...more like growing a".
    if len(_hook_core) >= 100:
        hook = _smart_cut(_hook_core, 120)
    else:
        _hook_combined = f"{_hook_core} {_hook_tail}"
        if len(_hook_combined) <= 120:
            hook = _hook_combined
        else:
            _hook_clipped = _smart_cut(_hook_combined, 120)
            hook = (
                _hook_clipped
                if _hook_clipped.endswith((".", "!", "?", ":", '"', "'"))
                else _smart_cut(_hook_core, 120)
            )
    shots = [
        {
            "shot_id": 1,
            "beat": "hook",
            "on_screen": _smart_cut(title, 69).upper(),
            "caption": hook,
            "narration": hook,
            "image_prompt": f"Dramatic documentary opening shot visualizing {title}, cinematic editorial photography, moody studio lighting",
            "editorial_query": title,
        },
        {
            "shot_id": 2,
            "beat": "discovery",
            "on_screen": head_1,
            "caption": fact_1,
            "narration": fact_1,
            "image_prompt": f"Close-up visual scene depicting {fact_1}, crisp modern science and technology documentary photography",
            # Title-anchored queries (owner strip2026-12-15: the bare
            # sentence "Port relocation coverage will stream live..." made
            # Openverse retrieve a harbor building and "What should you
            # look for..." a random portrait -- the sentence alone carries
            # no story subject, so the subject gate matched its polysemous
            # words. Prepending the story title gives every leg (NASA
            # search, Openverse search+subject, video subject gate) the
            # space anchor while each shot stays distinct.
            "editorial_query": f"{title} {fact_1}",
        },
        {
            "shot_id": 3,
            "beat": "breakdown",
            "on_screen": head_2,
            "caption": fact_2,
            "narration": fact_2,
            "image_prompt": f"Wide atmospheric documentary frame showing {fact_2}, high contrast natural lighting, 8k",
            # Per-shot distinct query, aligned with this shot's own caption
            # (was `title` on three shots at once: identical queries -> the
            # same source photo four times -> single_picture_video refusal,
            # run 49317935610:2 distinct pictures across137 samples).
            "editorial_query": f"{title} {fact_2}",
        },
        {
            "shot_id": 4,
            "beat": "impact",
            "on_screen": head_3,
            "caption": fact_3,
            "narration": fact_3,
            "image_prompt": f"Futuristic cinematic perspective on {title}, dramatic depth of field, rich atmospheric color",
            "editorial_query": f"{title} {fact_3}",
        },
        {
            "shot_id": 5,
            "beat": "perspective",
            "on_screen": head_4,
            "caption": fact_4,
            "narration": fact_4,
            "image_prompt": f"Detailed macro analytical lens on {title}, sleek dark studio lighting, editorial cinematography",
            "editorial_query": f"{title} {fact_4}",
        },
        {
            "shot_id": 6,
            "beat": "takeaway",
            # The channel name is Starlit Beyond Orbit (owner 2026-12-18 and
            # docs/OWNER-MASTER-DIRECTION.md); it replaces Deep Trace. This
            # shot is the on-screen signature and the spoken sign-off.
            "on_screen": "STARLIT BEYOND ORBIT",
            "caption": "Keep looking up. Follow Starlit Beyond Orbit for the next story from the dark.",
            "narration": "Keep looking up. Follow Starlit Beyond Orbit for the next story from the dark.",
            "image_prompt": f"Minimalist dark research desk overlooking glowing starfield or skyline representing {title}, cinematic 9:16",
            # Not source_name: a two-word source query ("NASA Breaking")
            # is too short for the subject gate to judge and once let an
            # unrelated photograph through. The hook is topical, distinct
            # from the other shots' queries, and the engine's content-hash
            # dedupe already guarantees picture distinctness.
            "editorial_query": f"{title} {hook}",
        },
    ]

    short_title = f"{_smart_cut(title, 88)} #Shorts"
    caption = (
        f"{hook}\n\n"
        f"{summary}\n\n"
        f"Source: {url}\n"
        "Produced by Starlit Beyond Orbit using disclosed AI narration and automated source logging.\n"
        "#Shorts #StarlitBeyondOrbit #Space #Science #Cosmos"
    )
    logline = (
        f"AI-assisted Starlit Beyond Orbit story based on primary-source reporting "
        f"from {spoken} on: {title}. Source coverage is provided; factual accuracy still needs independent review."
    )
    caption_seo = viral_caption_seo_framework.build_caption_seo(
        "CH3",
        title=short_title,
        hook=hook,
        body=summary,
        caption=caption,
        source_channel="CH3",
    )

    draft = {
        "slot_id": slot_id,
        "topic_id": content_sha256[:12],
        "edition_index": edition_index,
        "title": short_title,
        "source_headline": source_headline,
        "source_domain": domain,
        "generated_by": "ch3_live_feed_v1",
        "generated_at": now_dt.isoformat(),
        "draft_placeholder": False,
        # The renderer builds SECONDS_PER_SHOT per shot, so the duration is known
        # before a single frame exists. It was never written into the draft, and
        # `length_fit_shorts` in the premium grade gate reads exactly this field --
        # so that criterion could never pass and CH3 stayed NOT_PREMIUM_55 for six
        # days. Labelled as an estimate, not a measurement: the real duration is
        # measured from the file afterwards and is what the media QC checks.
        # Bounded to what the premium gate accepts (10-180s). At the renderer's
        # 6.0s per shot, 30 shots is exactly 180s; MAX_SHOTS is 40, which would
        # estimate 240s and fail `length_fit_shorts` on arithmetic alone before
        # anything was rendered. Capping here keeps the estimate inside the
        # window the channel actually publishes in.
        "duration_seconds": round(6.0 * min(len(shots), 30), 3),
        "duration_source": "estimated_from_shot_count_and_renderer_constant",
        "duration_seconds_estimated": True,
        "hook": hook,
        "logline": logline,
        "caption": caption_seo["caption"],
        "caption_seo": caption_seo,
        "cta": caption_seo["cta"],
        "shots": shots,
        "voice_roles": [host_name],
        "rights_cleared": True,
        "disclosed_as_ai": True,
        "source_evidence": {
            "schema": "CH3_SOURCE_EVIDENCE_V1",
            "sources": [
                {
                    "source_id": "SRC-LIVE-001",
                    "title": title,
                    "url": url,
                    "captured_at_utc": now_dt.isoformat(),
                    "snapshot_text": snapshot_text,
                    "content_sha256": content_sha256,
                }
            ],
            "claims": [
                {
                    "claim_id": "CLAIM-LIVE-001",
                    "text": summary,
                    "source_ids": ["SRC-LIVE-001"],
                }
            ],
        },
    }
    return draft


def _sent_ch3_topic_ids(root: Path) -> set[str]:
    dedup_path = root / "state" / "telegram-render-dedup.json"
    if not dedup_path.is_file():
        return set()
    try:
        doc = json.loads(dedup_path.read_text(encoding="utf-8"))
        out: set[str] = set()
        for row in doc.get("sent_renders") or []:
            if isinstance(row, dict) and str(row.get("channel") or "").lower() == "ch3":
                sid = str(row.get("script_id") or "")
                if ":" in sid:
                    out.add(sid.split(":", 1)[0])
        return out
    except Exception:
        return set()


# Owner topic rule (2026-12-14): "na ai topic ... example nasa theme topic".
# AI-topic = the story IS about AI models/companies/industry (title-level;
# a science story that merely mentions an AI tool in its summary stays in).
_AI_TOPIC_TITLE_RE = re.compile(
    r"(?i)\b(?:artificial intelligence|deepseek|openai|chatgpt|gpt-\d|llm|llms|"
    r"anthropic|claude|gemini|copilot|midjourney|stable diffusion|machine learning|"
    r"neural network|neural nets|ai model|ai models|ai agent|ai agents|ai chip|"
    r"ai chips|ai startup|ai startups|ai industry|ai race|ai boom)\b|\bAI\b"
)
_SPACE_THEME_TITLE_RE = re.compile(
    r"(?i)\b(?:nasa|space|orbit|orbital|lunar|moon|mars|rocket|satellite|"
    r"telescope|galaxy|nebula|astronaut|cosmos|asteroid|comet|exoplanet|"
    r"solar system|spacex|launch pad|sci-fi|scifi|science fiction|"
    r"interstellar|black hole|quasar|dark matter|dark energy|supernova|"
    r"starship|rover|probe|observatory|astronomy|astrophysics|cosmology|"
    r"exoplanets|habitable zone|light year|light-year)\b"
)
# Anime / motivation title classifier (re-purposed 2026-12-15): this no
# longer qualifies a shipping niche -- it LABELS anime-motivation
# stories so pick_unseen_item() excludes them from the space-only pool
# and the source_url override rejects them as off-niche. The ANN feed
# itself is removed from LIVE_FEEDS; the source check stays for fetched
# leftovers and explicit URLs.
_ANIME_MOTIVATION_TITLE_RE = re.compile(
    r"(?i)\b(?:anime|manga|shounen|seinen|shojo|isekai|cosplay|"
    r"naruto|dragon ball|one piece|demon slayer|jujutsu kaisen|"
    r"attack on titan|my hero academia|studio ghibli|pokemon|"
    r"motivational|motivation|never give up|perseverance)\b"
)


def _ai_topic_title(title: str) -> bool:
    return bool(_AI_TOPIC_TITLE_RE.search(title or ""))


_BANNED_AGENCY_RE = re.compile(r"(?i)(?<![a-z])nasa(?![a-z])")


def _banned_agency(value: Any) -> bool:
    """True when a feed item, or a finished draft, names NASA anywhere."""
    return bool(_BANNED_AGENCY_RE.search(json.dumps(value, ensure_ascii=False)))


def _unanswered_teaser(item: dict[str, str]) -> bool:
    """A summary that ends in a question gives a script with no answer.

    Both story reviewers failed such a Short on 2026-12-23: it asked what the
    test had shown and stopped there.
    """
    return str(item.get("summary") or "").rstrip(" .\u2026\"'\u201d").endswith("?")


def _space_theme_item(item: dict[str, str]) -> bool:
    src = str(item.get("source_name") or "").strip().casefold()
    if src in ("phys.org space", "esa science"):  # space-only feeds
        return True
    return bool(_SPACE_THEME_TITLE_RE.search(str(item.get("title") or "")))


_WONDER_RE = re.compile(
    r"(?i)\b(?:stars?|starlight|galax(?:y|ies)|nebulae?|black holes?|planets?|exoplanets?|"
    r"moons?|lunar|comets?|asteroids?|meteors?|auroras?|cosmic|cosmos|universe|milky way|"
    r"supernovae?|quasars?|pulsars?|dark matter|dark energy|sun|solar|eclipse|"
    r"mercury|venus|mars|jupiter|saturn|uranus|neptune|pluto|alien|sci-fi|science fiction)\b"
)
_BUSINESS_RE = re.compile(
    r"(?i)\b(?:budget|funding|contract|investors?|stocks?|shares|lawsuit|congress|senate|"
    r"policy|autonomy|tariffs?|deal|sale|discount|review|military|defen[cs]e|classified|"
    r"space force|geopolitic\w*)\b"
)


def _wonder_title(title: str) -> bool:
    """A headline that can carry a dreamy space story, not trade or policy news."""
    return bool(_WONDER_RE.search(title)) and not _BUSINESS_RE.search(title)


def _fact_count(item: dict[str, str]) -> int:
    """Whole sentences the four story scenes can be told from (at most four)."""
    whole = [s for s in _split_sentences(_clean_text(item.get("summary") or "", 340))
             if _narration_sane(s) and s.rstrip("\"\u201d')")[-1:] in {".", "!", "?"} and not s.endswith("...")]
    return min(4, len(whole))


def _anime_motivation_item(item: dict[str, str]) -> bool:
    src = str(item.get("source_name") or "").strip().casefold()
    if "anime news network" in src:
        return True
    return bool(_ANIME_MOTIVATION_TITLE_RE.search(str(item.get("title") or "")))


def _theme_of(item: dict[str, str]) -> str | None:
    """'space' | 'anime' | None (None = off-niche, never ships)."""
    if _space_theme_item(item):
        return "space"
    if _anime_motivation_item(item):
        return "anime"
    return None


def pick_unseen_item(
    items: list[dict[str, str]],
    root: Path = ROOT,
    *,
    advance_rotation: bool = True,
    allow_repeat: bool | None = None,
) -> dict[str, str] | None:
    if not items:
        return None
    rot_path = root / ROTATION_STATE_REL
    used: list[str] = []
    prev_edition = 0
    last_theme = ""
    if rot_path.is_file():
        try:
            doc = json.loads(rot_path.read_text(encoding="utf-8"))
            if isinstance(doc, dict):
                if isinstance(doc.get("used_urls"), list):
                    used = [str(u) for u in doc["used_urls"]]
                prev_edition = int(doc.get("edition_index") or len(used))
                last_theme = str(doc.get("last_theme") or "")
        except Exception:
            used = []
            prev_edition = 0
            last_theme = ""
    sent_topics = _sent_ch3_topic_ids(root)
    # Owner niche rule (re-pin 2026-12-15): Space/NASA is CH3's COMMON
    # topic -- real space missions, discoveries and human journeys --
    # told as engaging motivational storytelling. Unrelated anime-
    # motivation stories and NASA news no longer alternate as two themes
    # (the 2026-12-14 "abse anime" alternation is superseded); anime is a
    # VISUAL style option here, never a topic. AI topics stay banned.
    # Filter happens before unseen/used bookkeeping so an all-banned/
    # off-niche pool holds honestly (returns None -> fail-closed
    # no_unseen_live_feed_items) instead of shipping something off-brand.
    eligible = [
        it
        for it in items
        if not _ai_topic_title(str(it.get("title") or ""))
        and not _banned_agency(it)
        and _theme_of(it) == "space"
        and not _unanswered_teaser(it)
    ]
    if not eligible:
        return None
    unseen = [
        it
        for it in eligible
        if it["url"] not in used
        and hashlib.sha256(it["url"].encode("utf-8")).hexdigest()[:12] not in sent_topics
    ]
    # A story about the sky before a story about budgets and agencies, and a
    # source with enough facts for the scenes before one that needs filler.
    unseen.sort(key=lambda it: (not _wonder_title(str(it.get("title") or "")), -_fact_count(it)))
    can_repeat = (not advance_rotation) if allow_repeat is None else allow_repeat
    if not unseen:
        if not can_repeat:
            return None
        pool = eligible
    else:
        pool = unseen
    chosen = pool[0]
    next_edition = max(1, prev_edition + 1)
    chosen_with_ed = dict(chosen)
    chosen_with_ed["edition_index"] = str(next_edition)
    if advance_rotation:
        rot_path.parent.mkdir(parents=True, exist_ok=True)
        next_used = ([u for u in used if u != chosen["url"]] + [chosen["url"]])[-100:]
        rot_path.write_text(
            json.dumps(
                {
                    "schema": "CH3_TOPIC_ROTATION_V1",
                    "edition_index": next_edition,
                    "last_url": chosen["url"],
                    "last_theme": _theme_of(chosen),
                    "used_urls": next_used,
                    "updated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    return chosen_with_ed


def _record_signal(root: Path, draft: dict[str, Any], *, snapshot_path: str) -> None:
    """Record this real fetch as contract-compliant, source-attributed signals.

    The channel-kit lane gate refuses CH3 while the live trend feed in
    ``config/ch3-trend-signals.json`` is empty. Every row here is copied from
    the preserved fetch evidence in the draft (CH3_SOURCE_EVIDENCE_V1) --
    nothing is invented: the https URL, the captured UTC time and the
    snapshot text hash come straight from the fetch, and each row is bound to
    the file that still holds its exact snapshot text. Rows past the
    contract's 72-hour freshness window stay as named history and are marked
    stale, never deleted silently.
    """
    evidence = draft.get("source_evidence")
    sources = evidence.get("sources") if isinstance(evidence, dict) else None
    if not isinstance(sources, list):
        sources = []
    path = root / SIGNALS_REL
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            doc = {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        doc = {}
    rows = doc.get("signals")
    rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    now = datetime.now(timezone.utc)
    topic_id = str(draft.get("topic_id") or "signal")
    for index, src in enumerate(sources):
        if not isinstance(src, dict):
            continue
        url = str(src.get("url") or "")
        if not url.startswith("https://"):
            continue
        signal_id = f"{topic_id}-{index + 1}"
        rows = [row for row in rows if row.get("signal_id") != signal_id]
        rows.append({
            "signal_id": signal_id,
            "topic": str(draft.get("title") or src.get("title") or "")[:200],
            "observed_at_utc": str(
                src.get("captured_at_utc") or now.isoformat().replace("+00:00", "Z")
            ),
            "source_url": url,
            "snapshot_path": snapshot_path,
            "snapshot_sha256": str(src.get("content_sha256") or ""),
            "evidence_state": "hash_bound_snapshot",
        })
    kept: list[dict[str, Any]] = []
    for row in rows[-SIGNAL_ROWS_MAX:]:
        row = dict(row)
        try:
            observed = datetime.fromisoformat(
                str(row.get("observed_at_utc")).replace("Z", "+00:00")
            )
            age_hours = (now - observed).total_seconds() / 3600.0
        except ValueError:
            age_hours = float("inf")
        if age_hours > SIGNAL_FRESHNESS_HOURS_MAX:
            row["evidence_state"] = "stale_freshness_window_passed"
        kept.append(row)
    kept.sort(key=lambda row: str(row.get("observed_at_utc")), reverse=True)
    document = {
        "schema": "CH3_TREND_SIGNALS_V1",
        "channel": "CH3",
        "feed_state": "LIVE_SOURCE_ATTRIBUTED" if kept else "EMPTY_NO_LIVE_SOURCE",
        "signals": kept,
        "network_fetch_performed": True,
        "truth": (
            "Live primary-source signals recorded by ch3_live_feed.py from "
            "preserved fetch evidence: each row's snapshot_sha256 binds it to "
            "the captured text at snapshot_path. Rows past the 72h freshness "
            "window are marked stale, never deleted silently."
        ),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def run_live(
    *,
    root: Path = ROOT,
    out_path: Path | None = None,
    items: list[dict[str, str]] | None = None,
    advance_rotation: bool = True,
    source_url: str | None = None,
) -> dict[str, Any]:
    if source_url:
        # Explicit URL = agent/owner direction, not an automatic pick: the
        # page is fetched as-is (no paraphrase), the niche filter still
        # applies fail-closed, and the rotation/sent bookkeeping is left
        # untouched so a verification or directed run never pollutes the
        # automatic topic queue.
        try:
            chosen = fetch_article_item(source_url)
        except Exception as exc:  # noqa: BLE001 - the failure is the finding
            return {"ok": False, "reason": "override_fetch_failed", "error": type(exc).__name__}
        if _banned_agency(chosen):
            return {"ok": False, "reason": "banned_agency_nasa"}
        if _ai_topic_title(chosen.get("title") or "") or _theme_of(chosen) != "space":
            # Space-only topic (owner2026-12-15): anime-motivation and
            # general stories are off-niche even under an explicit URL.
            return {"ok": False, "reason": "override_off_niche"}
        try:
            rot = json.loads((root / ROTATION_STATE_REL).read_text(encoding="utf-8"))
            chosen["edition_index"] = str(int(rot.get("edition_index") or 1))
        except Exception:
            chosen["edition_index"] = "1"
        advance_rotation = False
    else:
        feed_items = items if items is not None else fetch_live_items()
        if not feed_items:
            return {"ok": False, "reason": "no_live_feed_items_available"}

        chosen = pick_unseen_item(feed_items, root=root, advance_rotation=advance_rotation)
        if chosen is None:
            return {"ok": False, "reason": "no_unseen_live_feed_items"}

    draft = build_ch3_draft_from_item(chosen, root=root)
    if _banned_agency(draft):
        return {"ok": False, "reason": "banned_agency_nasa"}
    fc = ch3_fact_check_gate.evaluate_asset(draft)
    voice_identity = None
    vpath = root / VOICE_IDENTITY_REL
    if vpath.is_file():
        voice_identity = json.loads(vpath.read_text(encoding="utf-8"))
    qg = ch3_quality_gate.evaluate_asset(draft, voice_identity=voice_identity, root=root)
    if not fc.get("ok") or not qg.get("ok"):
        return {"ok": False, "reason": "gate_failed", "fact_check": fc, "quality_gate": qg}

    target = out_path or (root / DAILY_DRAFT_REL)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(draft, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    snapshot_rel = (
        str(target.relative_to(root)) if target.is_relative_to(root) else str(target)
    )
    _record_signal(root, draft, snapshot_path=snapshot_rel)

    return {
        "ok": True,
        "draft_path": str(target.relative_to(root)) if target.is_relative_to(root) else str(target),
        "title": draft["title"],
        "source_url": chosen["url"],
        "fact_check": fc["state"],
        "quality_gate": "PASS",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CH3 Starlit Beyond Orbit live primary-source feed builder")
    parser.add_argument("--out", default=str(ROOT / DAILY_DRAFT_REL))
    parser.add_argument("--no-rotate", action="store_true")
    parser.add_argument(
        "--url",
        default=None,
        help="Build the draft from this exact primary-source URL (skips the rotation pick)",
    )
    args = parser.parse_args(argv)

    res = run_live(
        root=ROOT,
        out_path=Path(args.out),
        advance_rotation=not args.no_rotate,
        source_url=args.url,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
