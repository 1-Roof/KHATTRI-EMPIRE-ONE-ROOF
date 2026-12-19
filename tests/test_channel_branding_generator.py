"""Tests for the channel branding generator (2026-12-19)."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts import channel_branding_generator as g


def _fake_art(width: int, height: int) -> bytes:
    img = Image.new("RGB", (width, height))
    px = img.load()
    for y in range(height):
        for x in range(width):
            v = (x * 31 + y * 17 + (x * y) % 251) % 256
            px[x, y] = (v, (v * 3) % 256, (255 - v))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class SpecTests(unittest.TestCase):
    def test_all_specs_have_wordmark_prompts_and_seeds(self):
        for name, spec in g.CHANNEL_SPECS.items():
            for key in ("wordmark", "tagline", "dp_prompt", "banner_prompt",
                        "seed_dp", "seed_banner", "palette"):
                self.assertTrue(spec.get(key), f"{name}.{key}")

    def test_prompts_carry_no_brand_text_or_ai_marks(self):
        for name, spec in g.CHANNEL_SPECS.items():
            for key in ("dp_prompt", "banner_prompt"):
                text = spec[key].lower()
                self.assertIn("no text", text, f"{name}.{key}")
                self.assertNotIn("watermark.", text.replace("no watermark", ""))


class GenerateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _fake_fetch(self, prompt, width, height, seed, timeout=45.0, visual_style=""):
        return _fake_art(width, height)

    def test_generate_writes_both_assets_at_exact_sizes(self):
        report = g.generate_channel_assets("ch2", fetcher=self._fake_fetch, root=self.root)
        self.assertTrue(report["profile-picture"]["ok"])
        self.assertTrue(report["channel-banner"]["ok"])
        verdict = g.verify_channel_assets("ch2", root=self.root)
        self.assertTrue(verdict["ok"])

    def test_verify_flags_missing_and_wrong_size(self):
        self.assertFalse(g.verify_channel_assets("facebook", root=self.root)["ok"])
        base = self.root / "channel-kits" / "facebook" / "branding"
        base.mkdir(parents=True)
        Image.new("RGB", (10, 10)).save(base / "profile-picture.png")
        Image.new("RGB", (2048, 1152)).save(base / "channel-banner.png")
        verdict = g.verify_channel_assets("facebook", root=self.root)
        kinds = {c["kind"]: c["ok"] for c in verdict["checks"]}
        self.assertFalse(kinds["profile-picture"])

    def test_starlit_assets_are_staged_alternates(self):
        report = g.generate_channel_assets("ch3-starlit", fetcher=self._fake_fetch, root=self.root)
        self.assertTrue(report["staged_alternate"])
        path = self.root / "channel-kits" / "ch3" / "branding" / "channel-banner-starlit-alternate.png"
        self.assertTrue(path.is_file())
        # The primary DeepTrace path is untouched by the alternate.
        self.assertFalse((self.root / "channel-kits" / "ch3" / "branding" / "channel-banner.png").exists())

    def test_kit_branding_block_written(self):
        kit_dir = self.root / "channel-kits" / "ch2"
        kit_dir.mkdir(parents=True)
        (kit_dir / "kit.json").write_text(json.dumps({"channel_id": "CH2"}), encoding="utf-8")
        result = g.update_kit_branding("ch2", root=self.root)
        self.assertTrue(result["ok"])
        kit = json.loads((kit_dir / "kit.json").read_text(encoding="utf-8"))
        self.assertEqual(kit["branding"]["dimensions"], [1024, 1024])
        self.assertIn("circular-crop-safe", kit["branding"]["crop_safe"])

    def test_procedural_fallback_when_flux_down(self):
        report = g.generate_channel_assets(
            "facebook", fetcher=lambda *a, **k: None, root=self.root)
        self.assertTrue(report["profile-picture"]["ok"])
        self.assertEqual(report["profile-picture"]["source"], "procedural")
        self.assertTrue(report["channel-banner"]["ok"])
        self.assertTrue(g.verify_channel_assets("facebook", root=self.root)["ok"])

    def test_no_personal_names_in_specs(self):
        self.assertNotIn("Prav" + "een", json.dumps(g.CHANNEL_SPECS))


if __name__ == "__main__":
    unittest.main()
