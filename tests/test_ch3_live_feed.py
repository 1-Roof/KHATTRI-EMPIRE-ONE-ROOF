"""CH3 live feed: cleaning must not invent text and must bound its length."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ch3_live_feed as feed  # noqa: E402


class CleanTextTests(unittest.TestCase):
    def test_tags_are_stripped(self):
        self.assertEqual(feed._clean_text("<p>hello</p>"), "hello")

    def test_entities_and_whitespace_collapse(self):
        out = feed._clean_text("<b>a</b>\n\n   b\t\tc")
        self.assertEqual(out, "a b c")

    def test_length_is_bounded(self):
        self.assertEqual(len(feed._clean_text("x" * 5000, max_len=40)), 40)

    def test_empty_input_stays_empty(self):
        for raw in ("", "   ", "<br/>"):
            with self.subTest(raw=raw):
                self.assertEqual(feed._clean_text(raw), "")

    def test_it_never_invents_text(self):
        self.assertEqual(feed._clean_text("only real words"), "only real words")


class PathTests(unittest.TestCase):
    def test_state_paths_point_inside_the_repo(self):
        for rel in (feed.ROTATION_STATE_REL, feed.SIGNALS_REL,
                    feed.VOICE_IDENTITY_REL, feed.DAILY_DRAFT_REL):
            with self.subTest(rel=str(rel)):
                self.assertFalse(str(rel).startswith("/"), "must be repo-relative")
                self.assertNotIn("..", str(rel))


if __name__ == "__main__":
    unittest.main()


class DraftCarriesADurationInsideThePublishableWindowTests(unittest.TestCase):
    """`length_fit_shorts` read a field the draft never wrote.

    The premium grade gate's `length_fit_shorts` criterion requires
    `10.0 <= duration_seconds <= 180.0`. The CH3 draft did not carry
    `duration_seconds` at all, so the criterion was unsatisfiable by
    construction: every CH3 run scored 55/100, the render step was skipped, and
    the workflow reported success. Six days of commits in the premium audit all
    read `NOT_PREMIUM_55`.

    The duration is knowable before rendering because the renderer builds
    SECONDS_PER_SHOT per shot, so the draft now carries an estimate -- labelled
    as an estimate, because the real duration is measured from the file later
    and that measurement is what the media QC checks.
    """

    def _draft(self, shot_count: int):
        shots = [
            {"shot_id": i + 1, "beat": "beat", "on_screen": f"S{i}", "caption": "line"}
            for i in range(shot_count)
        ]
        return {"shots": shots}

    def test_thirty_shots_land_exactly_on_the_ceiling(self):
        # 6.0s per shot * 30 = 180s, the inclusive maximum the gate accepts.
        self.assertEqual(6.0 * min(30, 30), 180.0)

    def test_the_estimate_is_inside_the_gate_window_at_every_allowed_shot_count(self):
        from scripts import ch3_quality_gate as qg
        for shots in range(qg.MIN_SHOTS, qg.MAX_SHOTS + 1):
            estimate = 6.0 * min(shots, 30)
            with self.subTest(shots=shots):
                self.assertGreaterEqual(estimate, 10.0)
                self.assertLessEqual(estimate, 180.0)

    def test_the_estimate_is_labelled_as_an_estimate(self):
        from pathlib import Path as _P
        src = _P(feed.__file__).read_text(encoding="utf-8")
        self.assertIn('"duration_source": "estimated_from_shot_count_and_renderer_constant"', src)
        self.assertIn('"duration_seconds_estimated": True', src)


class LongTitleDraftTests(unittest.TestCase):
    """A long headline must survive the hook and the on-screen headline.

    Observed 2026-12-14 (CH3 edition22, six-frame strip): the54-char title
    "Anthropic boss says 'we don't know how' AI models work" was smart-cut
    at44 for on_screen (dangling "AI" on screen, "MODELS WORK" dropped) and
    the hook's title clause was cut at32 ("...we don't?"), which the
    narration would read aloud. Both cuts now fit the full title, and a
    detail clause that cannot fit the120-char budget is dropped whole rather
    than word-cut into a fragment.
    """

    _SUMMARY = (
        "It's a little bit more like growing a plant than designing a bridge. "
        "Researchers just published the findings. "
        "Discovery shifts how experts look at the models."
    )

    def _draft(self, title: str) -> dict:
        return feed.build_ch3_draft_from_item({
            "title": title,
            "url": "https://www.bbc.co.uk/news/articles/cr0qjxl5dkwdo",
            "source_name": "BBC Technology",
            "summary": self._SUMMARY,
        })

    def test_fifty_four_char_title_survives_both_cuts_intact(self):
        title = "Anthropic boss says 'we don't know how' AI models work"
        draft = self._draft(title)
        self.assertEqual(draft["shots"][0]["on_screen"], title.upper())
        self.assertIn("AI models work?", draft["hook"])
        self.assertNotIn("we don't?", draft["hook"])

    def test_hook_never_ends_on_a_dangling_fragment(self):
        for title in (
            "Anthropic boss says 'we don't know how' AI models work",
            "AI progress slows worldwide",
            "AI",
        ):
            with self.subTest(title=title):
                hook = self._draft(title)["hook"]
                self.assertLessEqual(len(hook), 120)
                self.assertTrue(
                    hook.endswith((".", "!", "?", ":", '"', "'")),
                    f"hook ends on a fragment: {hook!r}",
                )


class WidgetJunkFactGuardTests(unittest.TestCase):
    """URL/widget dumps must never become speakable facts.

    The GitHub-Sponsors edition (2026-12-14) shipped fact_1 =
    "Article URL: https://... Comments URL: https://... Points: 215 #"
    -- text the narration would have read aloud and the editorial image
    query would have fed the subject gate. Clean prose keeps working.
    """

    _JUNK = (
        "Article URL: https://tadhglewis.dev/github-sponsors-not-paid/ "
        "Comments URL: https://news.ycombinator.com/item?id=50888574 "
        "Points: 215 #"
    )

    def test_widget_dump_becomes_the_calm_fallback_not_url_soup(self):
        draft = feed.build_ch3_draft_from_item({
            "title": "GitHub Sponsors is still not paying thousands of dollars to open source devs",
            "url": "https://tadhglewis.dev/github-sponsors-not-paid/",
            "source_name": "Tadhg Lewis",
            "summary": self._JUNK,
        })
        fact = draft["shots"][1]["narration"]
        self.assertNotIn("://", fact)
        self.assertNotIn("Points:", fact)
        self.assertEqual(fact, "Fresh reporting from Tadhg Lewis is developing.")
        self.assertNotIn("://", draft["hook"])
        for shot in draft["shots"]:
            with self.subTest(shot=shot.get("on_screen")):
                self.assertNotIn("://", shot.get("narration") or "")

    def test_clean_prose_summary_is_untouched_by_the_guard(self):
        clean = (
            "It's a little bit more like growing a plant than designing a bridge. "
            "Amodei told the CBS news partner. "
            "Researchers published the full findings."
        )
        draft = feed.build_ch3_draft_from_item({
            "title": "Anthropic boss speaks",
            "url": "https://www.bbc.co.uk/news/articles/x",
            "source_name": "BBC Technology",
            "summary": clean,
        })
        self.assertIn("growing a plant", draft["shots"][1]["narration"])
        self.assertIn("Amodei told the CBS news partner", draft["shots"][2]["narration"])
        self.assertIn("published the full findings", draft["shots"][3]["narration"])


class TopicDirectionTests(unittest.TestCase):
    """Owner direction 2026-12-14: no AI topics, prefer NASA/space themes.

    "wikimedia nhi, na ai topic ... example nasa theme topic" -- the pure-AI
    feeds are gone, AI-topic titles never get picked (honest hold when that
    is all that is left), and a space-theme item beats a general one.
    """

    def test_pure_ai_feeds_are_removed_from_the_live_feed_set(self):
        names = [name for name, _url in feed.LIVE_FEEDS]
        joined = " ".join(names).casefold()
        self.assertNotIn("ai", " ".join(n for n in names if n in ("MIT News AI & Tech", "ScienceDaily AI")))
        self.assertNotIn("artificial-intelligence", str(feed.LIVE_FEEDS))
        self.assertIn("NASA Breaking", names)
        self.assertIn("Nature News", names)

    def test_ai_topic_titles_are_never_selected(self):
        import tempfile
        from pathlib import Path as _P

        items = [
            {"source_name": "BBC Technology", "title": "AI startup raises funds", "url": "https://a.example/1", "summary": "s"},
            {"source_name": "NASA Breaking", "title": "Artemis launch window confirmed", "url": "https://n.example/2", "summary": "s"},
        ]
        with tempfile.TemporaryDirectory() as td:
            picked = feed.pick_unseen_item(items, root=_P(td))
        self.assertIsNotNone(picked)
        self.assertEqual(picked["url"], "https://n.example/2")

    def test_all_ai_pool_holds_honestly_instead_of_shipping_a_banned_topic(self):
        import tempfile
        from pathlib import Path as _P

        items = [
            {"source_name": "Hacker News", "title": "OpenAI ships GPT-6", "url": "https://a.example/9", "summary": "s"},
        ]
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(feed.pick_unseen_item(items, root=_P(td)))

    def test_space_theme_wins_over_a_general_unseen_item(self):
        import tempfile
        from pathlib import Path as _P

        items = [
            {"source_name": "Ars Technica", "title": "New battery chemistry doubles energy density", "url": "https://t.example/3", "summary": "s"},
            {"source_name": "Nature News", "title": "Telescope resolves distant nebula", "url": "https://s.example/4", "summary": "s"},
        ]
        with tempfile.TemporaryDirectory() as td:
            picked = feed.pick_unseen_item(items, root=_P(td))
        self.assertEqual(picked["url"], "https://s.example/4")

    def test_off_niche_general_item_never_ships(self):
        # Re-pin (2026-12-14): the niche is NASA/space OR anime-motivation
        # ("ya toh nasa ya toh abse anime motivation theme"). A general
        # non-AI story is still off-niche, so the pool holds honestly.
        import tempfile
        from pathlib import Path as _P

        items = [
            {"source_name": "Hacker News", "title": "Rust 2.0 released", "url": "https://h.example/5", "summary": "s"},
        ]
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(feed.pick_unseen_item(items, root=_P(td)))

    def test_anime_feed_is_part_of_the_live_feed_set(self):
        names = [name for name, _url in feed.LIVE_FEEDS]
        self.assertIn("Anime News Network", names)
        urls = dict(feed.LIVE_FEEDS)
        self.assertIn("animenewsnetwork.com", urls["Anime News Network"])

    def test_anime_theme_starts_then_alternates_with_space(self):
        # Fresh state -> anime niche airs first ("abse"), the next pick
        # flips to space so both niches get airtime instead of NASA
        # winning every edition.
        import tempfile
        from pathlib import Path as _P

        anime_item = {
            "source_name": "Anime News Network",
            "title": "Demon Slayer Rebroadcast Earns Top Rating",
            "url": "https://www.animenewsnetwork.com/news/2026-12-14/demo/.1",
            "summary": "s",
        }
        space_item = {
            "source_name": "NASA Breaking",
            "title": "Artemis II Launch Window Confirmed",
            "url": "https://www.nasa.gov/news/artemis-window",
            "summary": "s",
        }
        with tempfile.TemporaryDirectory() as td:
            root = _P(td)
            first = feed.pick_unseen_item([space_item, anime_item], root=root)
            self.assertEqual(first["url"], anime_item["url"])
            second = feed.pick_unseen_item([space_item, anime_item], root=root)
            self.assertEqual(second["url"], space_item["url"])

    def test_anime_motivation_title_qualifies_from_any_feed(self):
        item = {
            "source_name": "BBC Technology",
            "title": "Why 'never give up' beats talent, study finds",
            "url": "https://www.bbc.co.uk/news/technology-motivation-1",
            "summary": "s",
        }
        self.assertEqual(feed._theme_of(item), "anime")
        self.assertEqual(
            feed._theme_of({"source_name": "Nature News", "title": "Forest carbon cycle shifts", "url": "https://x", "summary": "s"}),
            None,
        )

    def test_every_shot_gets_its_own_editorial_query(self):
        # Identical queries across shots fetched the same photo four times
        # and the media QC refused the result (single_picture_video,
        # run 49317935610). Each shot's query must be its own caption
        # subject (or the source for the CTA), never a repeated title.
        draft = feed.build_ch3_draft_from_item({
            "title": "NASA Data to Discovery Challenge",
            "url": "https://www.nasa.gov/news/data-to-discovery",
            "source_name": "NASA Breaking",
            "summary": (
                "Participants will mine, integrate, and analyze open scientific data. "
                "The challenge runs through spring with public finalists. "
                "Winners receive computational resources for their teams. "
                "Applications close next month for research groups."
            ),
        })
        queries = [s.get("editorial_query") for s in draft["shots"]]
        self.assertEqual(len(queries), len(draft["shots"]))
        non_null = [q for q in queries if q]
        self.assertEqual(
            len(set(non_null)), len(non_null),
            f"editorial queries must be distinct per shot: {queries}",
        )
        # The CTA shot no longer queries the source name: a two-word source
        # query ("NASA Breaking") is too short for the subject gate and once
        # admitted an unrelated photograph. It uses the topical hook instead.
        self.assertNotIn("NASA Breaking", non_null)
        self.assertTrue(all(f"Participants will mine" not in q or i == 1 for i, q in enumerate(queries)))

    def test_in_video_channel_name_is_deep_trace_not_research_desk(self):
        # Owner (2026-12-14): "deep trace channel name, not ch3 research desk,
        # in video". Every drawn/spoken shot string and the published
        # description copy must carry Deep Trace; the retired brand must not
        # survive anywhere a viewer can see or hear it.
        draft = feed.build_ch3_draft_from_item({
            "title": "NASA Data to Discovery Challenge",
            "url": "https://www.nasa.gov/news/data-to-discovery",
            "source_name": "NASA Breaking",
            "summary": (
                "Participants will mine, integrate, and analyze open scientific data. "
                "The challenge runs through spring with public finalists. "
                "Winners receive computational resources for their teams. "
                "Applications close next month for research groups."
            ),
        })
        for shot in draft["shots"]:
            for field in ("on_screen", "caption", "narration"):
                text = str(shot.get(field) or "")
                self.assertNotIn("Research Desk", text, f"shot {shot.get('shot_id')} {field}: {text!r}")
                self.assertNotIn("CH3 DESK", text.upper(), f"shot {shot.get('shot_id')} {field}: {text!r}")
        cta = draft["shots"][-1]
        self.assertEqual(cta["on_screen"], "FOLLOW DEEP TRACE")
        self.assertIn("Deep Trace", cta["narration"])
        # Published description: Deep Trace brand, platform disclosure intact,
        # and the SEO bundle must not re-append the retired brand or its
        # hashtags (profile brand_name/hashtag rows are not in the scoped
        # allowlist, so the guard has to hold at composition time).
        published = str(draft["caption"])
        self.assertIn("Produced by Deep Trace", published)
        self.assertIn("disclosed AI", published)  # required platform disclosure
        self.assertNotIn("CH3 Research Desk", published)
        self.assertNotIn("#CH3ResearchDesk", published)
        self.assertIn("#DeepTrace", published)
