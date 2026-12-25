"""A craft-bar fps can be lost by one careless checkout — so pin it in code.

Run 39 ended with `git checkout scripts/ch3_asset_render_engine.py`, which silently
put `CH3_CINEMA_FPS` back to 24 while `config/channel-craft-bars.json` had been
asking every channel for `fps_min: 60` since the bar was written. The 60 fps patch
was real, verified work; the revert was invisible because nothing in the suite
compared the render engines' defaults with the bar they must satisfy.

These guards compare each channel's render default against its own bar, so the next
revert fails here instead of shipping a 24 fps "cinema" file.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BARS = json.loads((ROOT / "config/channel-craft-bars.json").read_text(encoding="utf-8"))["bars"]


def _engine(name: str):
    module = __import__(f"scripts.{name}", fromlist=["*"])
    return module


class TestCh3CinemaRate:
    def test_the_ch3_cinema_constant_meets_the_bar(self):
        engine = _engine("ch3_asset_render_engine")
        assert engine.CH3_CINEMA_FPS >= BARS["ch3"]["fps_min"], (
            f"CH3_CINEMA_FPS={engine.CH3_CINEMA_FPS} is below the ch3 bar fps_min={BARS['ch3']['fps_min']}"
        )

    def test_the_ch3_cinema_constant_is_the_bar_rate(self):
        engine = _engine("ch3_asset_render_engine")
        assert engine.CH3_CINEMA_FPS == 60

    def test_the_cinema_entry_defaults_to_the_constant(self):
        engine = _engine("ch3_asset_render_engine")
        entry = engine.render_ch3_cinema_short
        assert entry.__kwdefaults__ is not None
        assert entry.__kwdefaults__["fps"] == engine.CH3_CINEMA_FPS
        assert entry.__kwdefaults__["fps"] >= BARS["ch3"]["fps_min"]


class TestTheCinemaCanvasStaysInsideTheRepoBudget:
    """A 60 fps 1080x1920 daily file is 12.34 MB and trips snapshot_budget_gate
    (max_file_bytes 10,000,000). The canvas is therefore part of the contract."""

    def test_the_canvas_is_defined_and_vertical(self):
        engine = _engine("ch3_asset_render_engine")
        assert engine.CH3_CINEMA_HEIGHT > engine.CH3_CINEMA_WIDTH
        assert (engine.CH3_CINEMA_WIDTH, engine.CH3_CINEMA_HEIGHT) == (720, 1280)

    def test_the_canvas_is_not_larger_than_the_measured_budget_canvas(self):
        engine = _engine("ch3_asset_render_engine")
        assert engine.CH3_CINEMA_WIDTH * engine.CH3_CINEMA_HEIGHT <= 720 * 1280

    def test_the_cinema_entry_uses_the_canvas(self):
        engine = _engine("ch3_asset_render_engine")
        kw = engine.render_ch3_cinema_short.__kwdefaults__
        assert kw["width"] == engine.CH3_CINEMA_WIDTH
        assert kw["height"] == engine.CH3_CINEMA_HEIGHT


class TestEveryChannelEngineMeetsItsOwnBar:
    @pytest.mark.parametrize(
        "engine_name,lane,attribute",
        [
            ("ch2_video_assembler", "ch2", "DEFAULT_FPS"),
            ("instagram_asset_render_engine", "instagram", "DEFAULT_FPS"),
            ("ch3_asset_render_engine", "ch3", "DEFAULT_FPS"),
        ],
    )
    def test_default_fps_is_not_below_the_bar(self, engine_name, lane, attribute):
        engine = _engine(engine_name)
        value = getattr(engine, attribute)
        assert value >= BARS[lane]["fps_min"], (
            f"{engine_name}.{attribute}={value} is below the {lane} bar fps_min={BARS[lane]['fps_min']}"
        )

    def test_every_channel_asks_for_at_least_sixty(self):
        thin = {lane: bar["fps_min"] for lane, bar in BARS.items() if bar["fps_min"] < 60}
        assert thin == {}, f"these channel bars ask for less than 60 fps: {thin}"
