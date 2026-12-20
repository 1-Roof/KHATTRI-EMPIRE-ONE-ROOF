"""tests/test_dp_banner_gate.py — real DP/banner gate checks (owner 2026-12-21:
'dp banner k liye bhi gates etc agents pass check test audit bars tiers output
kahin bhi kami nahi')."""
from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import dp_banner_gate as dbg  # noqa: E402

import pytest  # noqa: E402


def _write_png(path: Path, w: int, h: int) -> None:
    """Minimal valid PNG (IHDR only) with real dimensions in header."""
    def chunk(typ: bytes, data: bytes) -> bytes:
        return (struct.pack('>I', len(data)) + typ + data +
                struct.pack('>I', zlib.crc32(typ + data) & 0xFFFFFFFF))

    ihdr = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) +
                     chunk(b'IDAT', zlib.compress(b'\x00')) + chunk(b'IEND', b''))


DECL_OK = {'no_ai_watermark': True, 'brand_name_exact': True,
           'character_canon_match': True, 'contrast_legibility_verified': True}


def test_youtube_dp_passes_with_declarations(tmp_path):
    p = tmp_path / 'dp.png'
    _write_png(p, 800, 800)
    out = dbg.validate_dp_banner(str(p), 'youtube', 'dp', declared=DECL_OK)
    assert out['pass'] is True
    assert out['tier'] == 'T3'
    assert out['evidence']['width'] == 800


def test_below_min_bar_fails(tmp_path):
    p = tmp_path / 'small.png'
    _write_png(p, 200, 200)
    out = dbg.validate_dp_banner(str(p), 'youtube', 'dp', declared=DECL_OK)
    assert out['pass'] is False
    assert out['reason'] == 'below_min_bar'


def test_non_square_dp_fails(tmp_path):
    p = tmp_path / 'wide.png'
    _write_png(p, 1200, 800)  # passes min bar (800x800) but aspect 1.5 != 1.0
    out = dbg.validate_dp_banner(str(p), 'youtube', 'dp', declared=DECL_OK)
    assert out['pass'] is False
    assert out['reason'] == 'aspect_not_square'


def test_banner_spec_per_channel(tmp_path):
    p = tmp_path / 'banner.png'
    _write_png(p, 2048, 1152)
    out = dbg.validate_dp_banner(str(p), 'youtube', 'banner', declared=DECL_OK)
    assert out['pass'] is True
    p2 = tmp_path / 'fbbanner.png'
    _write_png(p2, 820, 312)
    out2 = dbg.validate_dp_banner(str(p2), 'facebook', 'banner', declared=DECL_OK)
    assert out2['pass'] is True
    # IG banner bar
    p3 = tmp_path / 'ig.png'
    _write_png(p3, 1080, 1080)
    out3 = dbg.validate_dp_banner(str(p3), 'instagram', 'banner', declared=DECL_OK)
    assert out3['pass'] is True


def test_missing_declaration_fails_closed(tmp_path):
    p = tmp_path / 'dp.png'
    _write_png(p, 800, 800)
    out = dbg.validate_dp_banner(str(p), 'youtube', 'dp', declared={})
    assert out['pass'] is False
    assert out['reason'].startswith('declaration_unmet')


def test_label_without_proof_not_tier4(tmp_path):
    p = tmp_path / 'dp.png'
    _write_png(p, 800, 800)
    d = dict(DECL_OK)
    d['tier_proof_evidence'] = False
    out = dbg.validate_dp_banner(str(p), 'youtube', 'dp', declared=d)
    assert out['pass'] is True
    assert out['tier'] != 'T4'  # label without proof never reaches T4


def test_unknown_channel_fail_closed(tmp_path):
    p = tmp_path / 'dp.png'
    _write_png(p, 800, 800)
    out = dbg.validate_dp_banner(str(p), 'myspace', 'dp', declared=DECL_OK)
    assert out['pass'] is False


def test_every_platform_has_both_dp_and_banner_specs():
    # Owner correction 2026-12-21: "jab bolu saare toh check kar liya kro" —
    # Instagram ki DP hoti hai, Facebook ki bhi. ALL platforms must carry BOTH
    # dp and banner specs with real bars (checked, not assumed).
    for channel in ('youtube', 'instagram', 'facebook'):
        for kind in ('dp', 'banner'):
            spec = dbg.DP_BANNER_SPECS[channel][kind]
            assert spec['min'][0] > 0 and spec['min'][1] > 0
            assert spec['max'][0] >= spec['min'][0]
            assert spec['formats']


def test_file_missing_fail_closed(tmp_path):
    out = dbg.validate_dp_banner(str(tmp_path / 'nope.png'), 'youtube', 'dp', declared=DECL_OK)
    assert out['pass'] is False
    assert out['reason'] == 'file_missing'
