"""Tests for the empire hierarchy manager (2026-12-19)."""
from __future__ import annotations

import json
import unittest

from scripts import empire_hierarchy_manager as h


class LayerTests(unittest.TestCase):
    def setUp(self):
        self.layers = h.load_layers()
        self.report = h.hierarchy_report(self.layers)

    def test_roster_is_322_with_50_per_content_lane(self):
        lanes = {}
        for r in self.layers["roster"]["roles"]:
            lanes[r["lane"]] = lanes.get(r["lane"], 0) + 1
        self.assertEqual(lanes["trading_desk"], 72)
        for lane in ("ch1_unfortunately_human", "ch2_toonbaazi", "ch3_deeptrace",
                     "instagram_reels", "facebook_video"):
            self.assertEqual(lanes[lane], 50, lane)

    def test_army_is_200_with_core_plus_elastic(self):
        elastic = self.layers["hiring"]["elastic_200_workforce"]
        self.assertEqual(elastic["core_sovereign_allowlist"] + elastic["vetted_elastic_subworkers"], 200)
        self.assertEqual(elastic["total_empire_workforce"], 200)

    def test_crew_matrix_allocates_crew_per_channel(self):
        channels = self.layers["crew"]["channels"]
        total = sum(int(v.get("allocated_crew_count") or 0) for v in channels.values())
        self.assertEqual(total, 200)

    def test_every_channel_shows_manager_pods_and_crew(self):
        for name, row in self.report["channels"].items():
            self.assertTrue(row["manager"].get("id"), name)
            self.assertTrue(row["pods"], name)
            # The 200-army crew matrix allocates 40 per channel lane only; the
            # shared/trading lane is honest about having no channel crew row.
            if name == "SHARED_ONE_ROOF":
                self.assertIsNone(row["army_allocated_crew"], name)
            else:
                self.assertIsNotNone(row["army_allocated_crew"], name)

    def test_counts_add_up(self):
        c = self.report["counts"]
        self.assertEqual(c["roster_total"], 322)
        self.assertEqual(c["army_total"], 200)
        self.assertGreaterEqual(c["named_leads_live"], 40)

    def test_no_personal_names(self):
        blob = json.dumps(self.report).encode("utf-8")
        self.assertNotIn(b"Prav" + b"een", blob)


class PodCoverageTests(unittest.TestCase):
    """Every one of the 36 roster pods maps to a known interim lead."""

    def setUp(self):
        self.coverage = h.pod_coverage()

    def test_all_36_pods_mapped_no_phantoms(self):
        self.assertEqual(self.coverage["roster_pods"], 36)
        self.assertEqual(self.coverage["mapped_pods"], 36)
        self.assertEqual(self.coverage["unmapped_pods"], [])
        self.assertEqual(self.coverage["phantom_rows"], [])
        self.assertTrue(self.coverage["complete"])

    def test_every_interim_lead_is_a_known_agent(self):
        self.assertEqual(self.coverage["unknown_leads"], [])

    def test_statuses_are_only_named_lead_or_target_specialist(self):
        self.assertEqual(
            set(self.coverage["status_counts"]),
            {"NAMED_LEAD", "TARGET_SPECIALIST"},
        )
        self.assertEqual(
            sum(self.coverage["status_counts"].values()), 36,
        )

    def test_no_personal_names_in_crosswalk(self):
        blob = json.dumps(h._load(h.CROSSWALK_PATH)).encode("utf-8")
        self.assertNotIn(b"Prav" + b"een", blob)


class ArmySkillTests(unittest.TestCase):
    """The 200-army skills cover most target specialists; gaps stay honest."""

    def setUp(self):
        self.cov = h.army_skill_coverage()

    def test_eight_targets_covered_by_army_skills(self):
        self.assertEqual(self.cov["target_specialist_pods"], 9)
        self.assertEqual(len(self.cov["army_covered"]), 8)

    def test_genuine_gap_is_flagged_not_hidden(self):
        # memoria 3D CGI lighting/art has no crew skill - stays an honest gap.
        self.assertEqual(
            sorted(self.cov["army_uncovered_gaps"]),
            ["memoria_3d_cgi_lighting_and_art"],
        )

    def test_every_army_skill_exists_in_crew_matrix(self):
        layers = h.load_layers()
        skills = set(layers["crew"].get("micro_specialties_covered") or [])
        for row in self.cov["army_covered"]:
            for s in row["army_skills"]:
                self.assertIn(s, skills)


if __name__ == "__main__":
    unittest.main()
