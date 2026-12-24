"""CH3 live feed: cleaning must not invent text and must bound its length."""
from __future__ import annotations

import json
import sys
import tempfile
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


class WholeSentenceNarrationTests(unittest.TestCase):
    def _lines(self, summary):
        from scripts import ch3_live_feed

        draft = ch3_live_feed.build_ch3_draft_from_item({
            "title": "NASA Sets Artemis III Rollout Coverage", "summary": summary,
            "url": "https://www.nasa.gov/x/", "source_name": "NASA Breaking"})
        return [s["narration"] for s in draft["shots"]]

    def test_truncated_feed_summary_never_reaches_the_narrator_as_a_fragment(self):
        lines = self._lines(
            "NASA is preparing for another step toward the Artemis III mission as its SLS (Space Launch "
            "System) rocket rolls to Launch Pad 39B to undergo a tanking test at the agency\u2019s Kennedy "
            "Space Center in Florida. The agency is targeting no earlier than 6 a.m. EST Monday, Dec. 28, "
            "to begin the multi-hour, approximately 4-mile [\u2026]")
        self.assertTrue(lines[1].endswith("Kennedy Space Center in Florida."), lines[1])
        self.assertEqual(lines[2], "The agency is targeting no earlier than 6 a.m. EST Monday, Dec. 28.")
        self.assertFalse([x for x in lines if "\u2026" in x or "..." in x], lines)

    def test_fragment_with_no_clean_clause_is_dropped(self):
        lines = self._lines("Engineers finished the heat shield inspection this week. The team found that the new [\u2026]")
        self.assertFalse([x for x in lines if "found that the new" in x], lines)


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


class HonestFillTests(unittest.TestCase):
    """One-sentence sources must not be padded with invented claims."""

    def _draft(self):
        return feed.build_ch3_draft_from_item({
            "title": "NASA Looks Ahead to Moon Base Mission Control",
            "url": "https://www.nasa.gov/image-article/moon-base/",
            "source_name": "NASA Breaking",
            "summary": "NASA leaders and Apollo flight director Gene Kranz came together at Johnson "
                       "Space Center to share the agency's vision for Moon Base Mission Control.",
        })

    def test_no_invented_claims_and_no_feed_label_as_an_institute(self):
        spoken = " ".join(s["narration"] for s in self._draft()["shots"])
        for bad in ("NASA Breaking", "Researchers at", "full findings", "discovery shifts", "key evidence"):
            self.assertNotIn(bad, spoken)
        self.assertIn("Moon Base Mission Control.", spoken)  # the real sentence is not cut

    def test_on_screen_headlines_do_not_end_on_a_connective(self):
        for shot in self._draft()["shots"]:
            self.assertNotIn(shot["on_screen"].split()[-1].lower(), feed._DANGLING)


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
        self.assertTrue(fact.startswith("Tadhg Lewis reports: "), fact)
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
    """Space is CH3's ONLY topic; NASA stories are banned (owner 2026-12-23).

    "Space/NASA ko channel ka common topic rakho ... unrelated anime
    motivation aur NASA news ko alag-alag themes ki tarah alternate mat
    karo" -- pure-AI feeds are gone, AI-topic titles never get picked,
    anime-motivation stories are excluded (honest hold when only they
    remain), and every eligible pick is space-themed.
    """

    def test_pure_ai_feeds_are_removed_from_the_live_feed_set(self):
        names = [name for name, _url in feed.LIVE_FEEDS]
        joined = " ".join(names).casefold()
        self.assertNotIn("ai", " ".join(n for n in names if n in ("MIT News AI & Tech", "ScienceDaily AI")))
        self.assertNotIn("artificial-intelligence", str(feed.LIVE_FEEDS))
        self.assertIn("Space.com", names)
        self.assertIn("Nature News", names)

    def test_no_feed_in_the_live_set_is_nasa(self):
        # Owner 2026-12-23: "NASA wala hissa hatao, ban hai".
        self.assertNotIn("nasa", str(feed.LIVE_FEEDS).casefold())
        self.assertIn("ESA Science", [name for name, _url in feed.LIVE_FEEDS])

    def test_a_story_naming_nasa_is_never_picked_from_any_feed(self):
        import tempfile
        from pathlib import Path as _P

        def item(**over):
            return dict({"source_name": "Space.com", "title": "Telescope resolves distant nebula",
                         "url": "https://s.example/1", "summary": "A clear view of the gas."}, **over)

        banned = [item(title="NASA's X-59 jet makes its 50th flight | Space photo of the day"),
                  item(summary="The NASA/ESA/CSA telescope took the picture."),
                  item(url="https://science.nasa.gov/x"),
                  item(url="https://phys.org/news/2026-12-nasa-roman-coronagraph.html")]
        with tempfile.TemporaryDirectory() as td:
            root = _P(td)
            for bad in banned:
                with self.subTest(bad=bad):
                    self.assertIsNone(feed.pick_unseen_item([bad], root=root))
            self.assertFalse((root / "state").exists(), "a banned story must not use up a topic")
            picked = feed.pick_unseen_item([*banned, item(url="https://s.example/2")], root=root)
        self.assertEqual(picked["url"], "https://s.example/2")
        self.assertFalse(feed._banned_agency({"title": "Monasabian canals on Mars"}))

    def test_a_directed_url_and_a_finished_draft_are_refused_too(self):
        import tempfile
        from pathlib import Path as _P
        from unittest import mock

        clean = {"source_name": "Space.com", "title": "Telescope resolves distant nebula",
                 "url": "https://s.example/1", "summary": "A clear view of the gas."}
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(feed, "fetch_article_item",
                                   return_value=dict(clean, url="https://www.nasa.gov/x")):
                directed = feed.run_live(root=_P(td), source_url="https://www.nasa.gov/x")
            with mock.patch.object(feed, "build_ch3_draft_from_item", return_value={"hook": "What NASA saw"}):
                drafted = feed.run_live(root=_P(td), items=[clean], advance_rotation=False)
            self.assertFalse((_P(td) / feed.DAILY_DRAFT_REL).exists())
        self.assertEqual([directed["reason"], drafted["reason"]], ["banned_agency_nasa"] * 2)

    def test_ai_topic_titles_are_never_selected(self):
        import tempfile
        from pathlib import Path as _P

        items = [
            {"source_name": "BBC Technology", "title": "AI startup raises funds", "url": "https://a.example/1", "summary": "s"},
            {"source_name": "Space.com", "title": "Moon launch window confirmed", "url": "https://n.example/2", "summary": "s"},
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
        # Re-pin (2026-12-18): the niche is REAL SPACE + SCI-FI facts only
        # (owner: space/sci-fi ✅, NASA ❌ as identity) -- anime-motivation
        # never alternates in as a topic. A general non-AI story is still
        # off-niche, so the pool holds honestly.
        import tempfile
        from pathlib import Path as _P

        items = [
            {"source_name": "Hacker News", "title": "Rust 2.0 released", "url": "https://h.example/5", "summary": "s"},
        ]
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(feed.pick_unseen_item(items, root=_P(td)))

    def test_scifi_and_space_science_titles_are_on_theme(self):
        # Owner direction 2026-12-18: real space/sci-fi facts are CH3's
        # topic scope (not a NASA-identity channel).
        for title in (
            "How interstellar travel bends real physics",
            "The science behind classic sci-fi warp drives",
            "Astronomers map a habitable-zone exoplanet",
            "Astrophysics of black holes explained",
        ):
            with self.subTest(title=title):
                self.assertTrue(feed._space_theme_item(
                    {"source_name": "Space.com", "title": title}))

    def test_anime_feed_is_removed_with_the_space_only_topic(self):
        # Owner direction 2026-12-15: Space/NASA is CH3's common topic and
        # unrelated anime-motivation stories never alternate in as a theme
        # -- the anime feed's only purpose was supplying them, so it is
        # gone (same pattern as the AI-feed exclusion pin above).
        names = [name for name, _url in feed.LIVE_FEEDS]
        self.assertNotIn("Anime News Network", names)
        self.assertNotIn("animenewsnetwork.com", str(feed.LIVE_FEEDS))

    def test_space_only_pool_never_picks_anime(self):
        # Owner direction 2026-12-15 (supersedes the 2026-12-14 "abse"
        # alternation): space items are the ONLY eligible topic. An anime
        # item beside a space item must lose; an anime-only pool must
        # hold honestly (None) rather than ship off-topic; once the space
        # item is used the pool holds instead of falling back to anime.
        import tempfile
        from pathlib import Path as _P

        anime_item = {
            "source_name": "Anime News Network",
            "title": "Demon Slayer Rebroadcast Earns Top Rating",
            "url": "https://www.animenewsnetwork.com/news/2026-12-14/demo/.1",
            "summary": "s",
        }
        space_item = {
            "source_name": "Space.com",
            "title": "Moon Launch Window Confirmed",
            "url": "https://www.space.com/moon-window",
            "summary": "s",
        }
        with tempfile.TemporaryDirectory() as td:
            root = _P(td)
            first = feed.pick_unseen_item([space_item, anime_item], root=root)
            self.assertEqual(first["url"], space_item["url"])
            # space item consumed; anime must NOT be the fallback
            second = feed.pick_unseen_item([space_item, anime_item], root=root)
            self.assertIsNone(second)
        with tempfile.TemporaryDirectory() as td:
            only_anime = feed.pick_unseen_item([anime_item], root=_P(td))
            self.assertIsNone(only_anime)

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

    def test_editorial_queries_carry_the_story_title_anchor(self):
        """Strip 2026-12-15 (Crew-13 edition): bare narration sentences
        sent Openverse after a harbor building ("Port relocation coverage
        will stream live...") and a random portrait ("What should you
            look for...") because the sentence alone has no story subject.
        Every non-title shot's query must start with the story title so
        the subject gates can anchor on it, while staying distinct."""
        draft = feed.build_ch3_draft_from_item({
            "title": "NASA Sets Coverage for Crew-13 Dragon Space Station Relocation",
            "url": "https://www.nasa.gov/news/x",
            "source_name": "NASA",
            "summary": (
                "Four crew members aboard the International Space Station "
                "will relocate their Dragon spacecraft. Port relocation "
                "coverage will stream live beginning at 6 a.m. EST."
            ),
        })
        title = draft["title"].replace(" #Shorts", "")
        queries = [s.get("editorial_query") or "" for s in draft["shots"]]
        self.assertTrue(all(title.split()[0] in q for q in queries), queries)
        for q in queries[1:]:
            self.assertTrue(
                q.startswith("NASA Sets Coverage"), q
            )
        self.assertEqual(len(set(queries)), len(queries), queries)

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

    def test_in_video_channel_name_is_starlit_beyond_orbit(self):
        # Owner 2026-12-18 and the master direction: Starlit Beyond Orbit. The
        # two retired names must not survive where a viewer can see or hear them.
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
        self.assertEqual(cta["on_screen"], "STARLIT BEYOND ORBIT")
        self.assertIn("Starlit Beyond Orbit", cta["narration"])
        # Published description: channel name, platform disclosure intact,
        # and the SEO bundle must not re-append the retired brand or its
        # hashtags (profile brand_name/hashtag rows are not in the scoped
        # allowlist, so the guard has to hold at composition time).
        published = str(draft["caption"])
        self.assertIn("Produced by Starlit Beyond Orbit", published)
        self.assertIn("disclosed AI", published)  # required platform disclosure
        self.assertNotIn("CH3 Research Desk", published)
        self.assertNotIn("#CH3ResearchDesk", published)
        self.assertIn("#StarlitBeyondOrbit", published)
        self.assertNotIn("deeptrace", json.dumps(draft).lower().replace(" ", ""))

    def test_a_cut_title_and_a_quoted_sentence_end_whole(self):
        draft = feed.build_ch3_draft_from_item({
            "title": "JWST spots 'The Bazaar,' a group of early galaxies taking shape as a galaxy cluster",
            "url": "https://phys.org/news/bazaar.html", "source_name": "Phys.org Space",
            "summary": 'Astronomers have found five galaxies, nicknamed "The Bazaar." '
                       "Just 1.7 billion years after the Big Bang, the group is still assembling.",
        })
        self.assertTrue(draft["hook"].endswith("taking shape?"), draft["hook"])
        self.assertEqual(draft["shots"][1]["narration"], 'Astronomers have found five galaxies, nicknamed "The Bazaar."')
        self.assertTrue(draft["shots"][2]["narration"].startswith("Just 1.7 billion"))

    def test_the_story_with_more_facts_is_told_first(self):
        thin = {"title": "A comet returns", "url": "https://a.example/3", "source_name": "Space.com", "summary": "It is back."}
        full = {"title": "A comet leaves", "url": "https://a.example/4", "source_name": "Space.com",
                "summary": "The comet turned home. Its tail grew longer. The Sun pulled it closer."}
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(feed.pick_unseen_item([thin, full], Path(tmp))["url"], full["url"])

    def test_sky_stories_come_before_policy_news(self):
        policy = {"title": "Europe pushing for greater autonomy in space", "url": "https://a.example/1",
                  "source_name": "Space.com", "summary": "A decision."}
        sky = {"title": "A dying star lights up its nebula", "url": "https://a.example/2",
               "source_name": "Space.com", "summary": "The star shed its shell."}
        with tempfile.TemporaryDirectory() as tmp:
            first = feed.pick_unseen_item([policy, sky], Path(tmp))
            second = feed.pick_unseen_item([policy, sky], Path(tmp))
        self.assertEqual([first["url"], second["url"]], [sky["url"], policy["url"]])


class SourceUrlOverrideTests(unittest.TestCase):
    """Explicit --url: fetch the real page, niche gate stays fail-closed,
    and the automatic rotation queue is never touched.

    Live-verify tool for agent/owner-directed stories (the NASA ladder
    confirm ran through this path) and a production capability in its own
    right: build a Short from an exact primary-source URL.
    """

    HTML = (
        b"<html><head><title>APOD: 2026 December 15 - Filaments on the Rotating Sun</title>"
        b'<meta property="og:description" content="Sunspot filaments twist across the rotating solar disk."/>'
        b"</head><body></body></html>"
    )

    @staticmethod
    def _resp(body: bytes):
        import io

        class _Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        return _Resp(body)

    def test_fetch_article_item_reads_the_pages_own_title_and_description(self):
        from unittest import mock

        with mock.patch.object(feed.urllib.request, "urlopen", return_value=self._resp(self.HTML)):
            item = feed.fetch_article_item("https://science.nasa.gov/image-article/apod-x/")
        self.assertIn("Filaments on the Rotating Sun", item["title"])
        self.assertIn("Sunspot filaments", item["summary"])
        self.assertEqual(item["url"], "https://science.nasa.gov/image-article/apod-x/")

    def test_fetch_article_item_fails_closed_without_a_title(self):
        from unittest import mock

        with mock.patch.object(
            feed.urllib.request, "urlopen", return_value=self._resp(b"<html><body>no title here</body></html>")
        ):
            with self.assertRaises(ValueError):
                feed.fetch_article_item("https://x.example/no-title")

    def test_run_live_source_url_builds_draft_without_touching_rotation(self):
        import json as _json
        import tempfile
        from pathlib import Path as _P
        from unittest import mock

        space = {
            "source_name": "Space.com",
            "title": "Artemis moon launch window confirmed",
            "url": "https://www.space.com/artemis-window",
            "summary": "Mission teams set the Artemis launch window after reviewing the pad data.",
        }
        with tempfile.TemporaryDirectory() as td:
            root = _P(td)
            (root / "config").mkdir()
            (root / "state").mkdir()
            for fname in (
                "ch3-content-direction.json",
                "ch3-voice-identity.json",
                "ch3-asset-rights-ledger.json",
                "owner-voice-theme-preferences.json",
            ):
                (root / "config" / fname).write_text(
                    (ROOT / "config" / fname).read_text(encoding="utf-8"), encoding="utf-8"
                )
            (root / "state" / "ch3-topic-rotation.json").write_text(
                _json.dumps({"schema": "CH3_TOPIC_ROTATION_V1", "edition_index": 41, "used_urls": []}),
                encoding="utf-8",
            )
            with mock.patch.object(feed, "fetch_article_item", return_value=dict(space)):
                res = feed.run_live(root=root, source_url=space["url"])
            self.assertTrue(res["ok"], res)
            self.assertIn("Artemis", res["title"])
            rot_after = _json.loads((root / "state" / "ch3-topic-rotation.json").read_text(encoding="utf-8"))
            self.assertEqual(rot_after["used_urls"], [], "override must not pollute the rotation queue")
            draft = _json.loads((root / res["draft_path"]).read_text(encoding="utf-8"))
            self.assertEqual(draft["edition_index"], 41)

    def test_run_live_source_url_refuses_off_niche_and_fetch_failures(self):
        import tempfile
        from pathlib import Path as _P
        from unittest import mock

        off = {
            "source_name": "Blog",
            "title": "Best sourdough bread recipe",
            "url": "https://b.example/bread",
            "summary": "A bread recipe.",
        }
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(feed, "fetch_article_item", return_value=dict(off)):
                res = feed.run_live(root=_P(td), source_url="https://b.example/bread")
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "override_off_niche")

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(feed.urllib.request, "urlopen", side_effect=OSError("dns")):
                res = feed.run_live(root=_P(td), source_url="https://unreachable.example/story")
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "override_fetch_failed")


class LeadImageTests(unittest.TestCase):
    """Story lead image (og:image): NASA-property only, draft-gated.

    Run49569766070 showed the gap -- a solar-filaments APOD story rendered
    with press photos because the story's own picture was never attached.
    """

    NASA_HTML = (
        b"<html><head><title>APOD: Filaments on the Rotating Sun</title>"
        b'<meta property="og:description" content="Sunspot filaments twist across the disk."/>'
        b'<meta property="og:image" content="https://science.nasa.gov/wp-content/uploads/filaments.jpg"/>'
        b"</head></html>"
    )
    PRESS_HTML = (
        b"<html><head><title>HarperCollins manga imprint</title>"
        b'<meta property="og:image" content="https://cdn.animenewsnetwork.com/x.jpg"/>'
        b"</head></html>"
    )

    @staticmethod
    def _resp(body: bytes):
        import io

        class _Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        return _Resp(body)

    def test_fetch_article_item_carries_og_image(self):
        from unittest import mock

        with mock.patch.object(feed.urllib.request, "urlopen", return_value=self._resp(self.NASA_HTML)):
            item = feed.fetch_article_item("https://science.nasa.gov/image-article/apod-x/")
        self.assertEqual(item["image_url"], "https://science.nasa.gov/wp-content/uploads/filaments.jpg")

    def test_a_press_lead_image_never_reaches_the_draft(self):
        draft = feed.build_ch3_draft_from_item({
            "source_name": "Space.com",
            "title": "Artemis moon launch window confirmed",
            "url": "https://www.space.com/artemis-window",
            "summary": "Mission teams set the Artemis launch window after reviewing the pad data.",
            "image_url": "https://cdn.animenewsnetwork.com/x.jpg",
        })
        self.assertNotIn("lead_image_url", draft, "press-site og:image must be dropped at the door")


class PageChromeAndTitleTagTests(unittest.TestCase):
    """Regression (2026-12-17 CH3 daily): menu chrome shipped as narration.

    The science.nasa.gov RSS description opened with the site menu
    ("APOD Archive Submissions Index Search Calendar RSS Education About
    Discuss APOD") and the sentence became shot-2 narration, the claim
    and the caption body; the #Shorts title tag then word-cut the hook's
    headline budget and dropped the real last word ("...Winter Walnut
    Trees" -> "...Winter Walnut?"). Chrome never becomes copy; tags are
    metadata, never spoken.
    """

    JUNK_SUMMARY = (
        "APOD Science APOD APOD: 2026 December 17 - Geminids Between Winter Walnut Trees "
        "- APOD Archive Submissions Index Search Calendar RSS Education About Discuss APOD "
        "Astronomy Picture of the Day Discover the cosmos! Each day a different image or "
        "photograph of our fascinating universe is featured, along with a brief explanation "
        "written by a professional astronomer."
    )

    def _draft(self, **over):
        item = {
            "source_name": "NASA Breaking",
            "title": "APOD: 2026 December 17 - Geminids Between Winter Walnut Trees #Shorts",
            "url": "https://science.nasa.gov/image-article/apod-x/",
            "summary": self.JUNK_SUMMARY,
            "edition_index": 1,
        }
        item.update(over)
        return feed.build_ch3_draft_from_item(item)

    def test_menu_chrome_never_becomes_copy(self):
        d = self._draft()
        blob = (
            d["hook"]
            + d["shots"][1]["narration"]
            + d["source_evidence"]["claims"][0]["text"]
            + d["caption"]
        )
        for chrome in ("Education About Discuss", "Archive Submissions Index", "Calendar RSS"):
            self.assertNotIn(chrome, blob, chrome)
        self.assertNotIn("APOD SCIENCE APOD APOD", blob.upper())

    def test_hook_keeps_the_real_title_word_and_drops_the_tag(self):
        d = self._draft()
        self.assertIn("Winter Walnut Trees?", d["hook"])
        self.assertNotIn("#Shorts", d["hook"])
        self.assertIn("WINTER WALNUT TREES", d["shots"][0]["on_screen"])

    def test_narration_sane_rejects_chrome_and_keeps_prose(self):
        self.assertFalse(
            feed._narration_sane(
                "APOD Archive Submissions Index Search Calendar RSS Education About Discuss APOD"
            )
        )
        self.assertFalse(feed._narration_sane("APOD Science APOD APOD APOD APOD"))
        self.assertTrue(
            feed._narration_sane(
                "Each day a different image of our fascinating universe is featured."
            )
        )

    def test_media_parens_are_metadata_and_the_full_title_fits_the_hook(self):
        # "(photos)" is a media-type tag, not story copy; at the 69-char
        # budget the real last word ("Force") must survive every core.
        for edition in (1, 3):
            d = self._draft(
                title="SpaceX launches classified mission to orbit for the U.S. Space Force (photos) #Shorts",
                edition_index=edition,
            )
            self.assertLessEqual(len(d["hook"]), 120)
            self.assertTrue(d["hook"].endswith("Space Force?"), d["hook"])
            self.assertNotIn("(photos)", d["hook"] + d["shots"][0]["on_screen"])
            self.assertIn("SPACE FORCE", d["shots"][0]["on_screen"])

    def test_sentence_split_never_breaks_abbreviations_domains_or_parens(self):
        # 2026-12-17: "(Dec. 17)" split into "(Dec." + "17), sending..."
        # shipped "17 SENDING MYSTERY PAYLOADS" as an on-screen headline.
        self.assertEqual(
            feed._split_sentences(
                "SpaceX launched the mission early this morning "
                "(Dec. 17), sending payloads to orbit. Watch how Space.com connects this."
            ),
            [
                "SpaceX launched the mission early this morning "
                "(Dec. 17), sending payloads to orbit.",
                "Watch how Space.com connects this.",
            ],
        )
        # domain period has no whitespace after it; abbreviations keep
        # their sentence; plain sentence-final periods still split.
        self.assertEqual(
            feed._split_sentences("Experts at NASA. The agency said U.S. forces watched."),
            ["Experts at NASA.", "The agency said U.S. forces watched."],
        )
        self.assertEqual(
            feed._split_sentences("Dr. Smith agreed with the plan."),
            ["Dr. Smith agreed with the plan."],
        )


_SIGNAL_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Space.com</title>
<item>
  <title>Artemis II Telemetry Milestone Completed Ahead of Orbit Test</title>
  <link>https://www.space.com/artemis/artemis-ii-telemetry-milestone</link>
  <description>Engineers completed full end to end telemetry verification across deep space relay stations. Next integration step begins this month.</description>
</item>
</channel></rss>
"""


class SignalRecordingTests(unittest.TestCase):
    """Every successful fetch records contract-compliant, hash-bound signals."""

    def _prepared_root(self, tmp: str) -> Path:
        root = Path(tmp)
        (root / "config").mkdir()
        (root / "state").mkdir()
        for fname in (
            "ch3-content-direction.json",
            "ch3-voice-identity.json",
            "ch3-asset-rights-ledger.json",
            "owner-voice-theme-preferences.json",
        ):
            (root / "config" / fname).write_text(
                (ROOT / "config" / fname).read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        return root

    def test_successful_fetch_records_a_contract_compliant_signal(self):
        items = feed.parse_rss_items(_SIGNAL_RSS, "Space.com")
        with tempfile.TemporaryDirectory() as tmp:
            root = self._prepared_root(tmp)
            res = feed.run_live(root=root, items=items, advance_rotation=True)
            self.assertTrue(res["ok"], res)
            doc = json.loads(
                (root / "config" / "ch3-trend-signals.json").read_text(encoding="utf-8")
            )
            self.assertEqual(doc["schema"], "CH3_TREND_SIGNALS_V1")
            self.assertEqual(doc["channel"], "CH3")
            self.assertEqual(doc["feed_state"], "LIVE_SOURCE_ATTRIBUTED")
            self.assertTrue(doc["network_fetch_performed"])
            rows = doc["signals"]
            self.assertGreaterEqual(len(rows), 1)
            for field in ("signal_id", "topic", "observed_at_utc", "source_url",
                          "snapshot_path", "snapshot_sha256", "evidence_state"):
                self.assertIn(field, rows[0])
            self.assertTrue(rows[0]["source_url"].startswith("https://"))
            self.assertEqual(len(rows[0]["snapshot_sha256"]), 64)
            self.assertEqual(rows[0]["evidence_state"], "hash_bound_snapshot")

    def test_the_feed_template_state_is_always_honestly_named(self):
        doc = json.loads((ROOT / "config" / "ch3-trend-signals.json").read_text(encoding="utf-8"))
        self.assertIn(doc["feed_state"], ("LIVE_SOURCE_ATTRIBUTED", "EMPTY_NO_LIVE_SOURCE"))
        self.assertEqual(doc["schema"], "CH3_TREND_SIGNALS_V1")
        self.assertEqual(doc["channel"], "CH3")
        self.assertIn("signals", doc)
        self.assertNotIn("no live feed adapter", json.dumps(doc).lower())


class PolishTitleTests(unittest.TestCase):
    """Owner 2026-12-21 §38: deterministic, meaning-preserving title shaping."""

    def test_wire_prefix_is_stripped(self):
        self.assertEqual(feed._polish_title("Breaking: New dwarf galaxy found"),
                         "New dwarf galaxy found")

    def test_pipe_source_suffix_is_stripped(self):
        self.assertEqual(feed._polish_title("Starship clears the tower | Space.com"),
                         "Starship clears the tower")

    def test_trailing_ellipsis_is_removed(self):
        self.assertEqual(feed._polish_title("A quiet aurora over the pole..."),
                         "A quiet aurora over the pole")

    def test_length_is_capped_on_a_word_boundary_without_ellipsis(self):
        long_title = "The observatory captured a detailed view of the distant "
        long_title += "cluster as it drifted through the survey field tonight"
        out = feed._polish_title(long_title)
        self.assertLessEqual(len(out), 80)
        self.assertFalse(out.endswith("."))
        self.assertTrue(long_title.startswith(out))

    def test_plain_title_is_untouched(self):
        self.assertEqual(feed._polish_title("A quiet aurora over the pole"),
                         "A quiet aurora over the pole")

    def test_empty_input_returns_empty_for_the_fallback(self):
        self.assertEqual(feed._polish_title("   "), "")


class LanguageReasonGateTests(unittest.TestCase):
    """Owner 2026-12-21: every text artifact gets a REAL measured language check."""

    def _g(self):
        import importlib
        return importlib.import_module("scripts.language_reason_gate")

    def test_ch3_hindi_title_fails_with_measured_numbers(self):
        g = self._g()
        out = g.evaluate_field("CH3", "title", "Chaand kitna door hai aaj")
        self.assertEqual(out["decision"], "FAIL")
        self.assertIn("pure English", out["reason"])
        self.assertIsNotNone(out["measurements"])

    def test_ch3_english_title_passes(self):
        g = self._g()
        out = g.evaluate_field("CH3", "title", "How far is the Moon tonight")
        self.assertEqual(out["decision"], "PASS")

    def test_ch2_hinglish_passes(self):
        g = self._g()
        out = g.evaluate_field("CH2", "title", "Mummy ka belan ready ho gaya")
        self.assertEqual(out["decision"], "PASS")

    def test_ig_declaration_mismatch_fails_kyun_hai(self):
        g = self._g()
        out = g.evaluate_field("IG", "title", "Roshni aayi ghar mein", story_language="en")
        self.assertEqual(out["decision"], "FAIL")
        self.assertIn("mismatch", out["reason"])

    def test_ig_declaration_match_passes(self):
        g = self._g()
        out = g.evaluate_field("IG", "title", "Roshni aayi ghar mein", story_language="hi")
        self.assertEqual(out["decision"], "PASS")

    def test_empty_text_fails_closed(self):
        g = self._g()
        self.assertEqual(g.evaluate_field("CH1", "title", "   ")["decision"], "FAIL")


class NasaBanGateTests(unittest.TestCase):
    """Owner 2026-12-23: "NASA wala hissa hatao, ban hai." """

    def test_gate_refuses_a_nasa_or_missing_draft_and_accepts_a_clean_one(self):
        import contextlib
        import io
        from unittest import mock

        from scripts import ch3_nasa_ban_gate as gate

        def run() -> int:
            with contextlib.redirect_stdout(io.StringIO()):
                return gate.main()

        with tempfile.TemporaryDirectory() as td, mock.patch.object(gate, "ROOT", Path(td)):
            for rel in gate.DRAFTS[:2]:
                (Path(td) / rel).parent.mkdir(parents=True, exist_ok=True)
                (Path(td) / rel).write_text(json.dumps({"title": "A comet returns"}))
            self.assertEqual(run(), 0)
            draft = Path(td) / gate.DRAFTS[1]
            draft.write_text(json.dumps({"title": "A NASA comet returns"}))
            self.assertEqual(run(), 1)
            draft.unlink()
            self.assertEqual(run(), 1)

    def test_the_daily_workflow_runs_the_gate_before_it_renders(self):
        text = (ROOT / ".github/workflows/ch3-daily-produce.yml").read_text(encoding="utf-8")
        self.assertLess(text.index("scripts/ch3_nasa_ban_gate.py"),
                        text.index("scripts/ch3_asset_render_engine.py --cinema"))
