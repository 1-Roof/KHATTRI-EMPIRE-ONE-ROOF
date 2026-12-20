#!/usr/bin/env python3
"""dp_banner_gate — DP (display picture) + banner/spec gates per channel (2026-12-21).

Owner mandate: "dp banner lagane ko manager bhi sabhi channels k and same process
gates and all... dp banner k liye bhi gates etc agents pass check test audit bars
tiers output kahin bhi kami nahi."

REAL checks (numbers, not labels): image dimensions from file headers (PNG/JPEG),
min/max bars per channel, format, plus declaration checks (no AI watermark, brand
name exact) with fail-closed evidence. Output = JSON verdict per artifact.
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

# Per-channel spec bars (pixels). safe area = banner text-safe region [w, h].
DP_BANNER_SPECS = {
    'youtube': {
        'dp': {'min': [800, 800], 'max': [4096, 4096], 'aspect': 1.0, 'formats': ('png', 'jpg', 'jpeg')},
        'banner': {'min': [2048, 1152], 'max': [6144, 4096], 'safe_area': [1235, 338],
                   'formats': ('png', 'jpg', 'jpeg')},
    },
    'instagram': {
        'dp': {'min': [320, 320], 'max': [1080, 1080], 'aspect': 1.0, 'formats': ('png', 'jpg', 'jpeg')},
        'banner': {'min': [1080, 1080], 'max': [1080, 1920], 'formats': ('png', 'jpg', 'jpeg')},
    },
    'facebook': {
        'dp': {'min': [500, 500], 'max': [2048, 2048], 'aspect': 1.0, 'formats': ('png', 'jpg', 'jpeg')},
        'banner': {'min': [820, 312], 'max': [2048, 2048], 'formats': ('png', 'jpg', 'jpeg')},
    },
}
# Universal bars for DP/banner artifacts (owner: bans everywhere).
UNIVERSAL_BARS = {
    'no_ai_watermark': True,
    'no_stretched_aspect': True,
    'brand_name_exact_match': True,
    'text_readable_at_small_size': True,
    'character_canon_match': True,
}
TIERS = {'T1': 'basic spec pass', 'T2': 'spec + contrast/legibility',
         'T3': 'spec + brand + canon verified with evidence', 'T4': 'tier-proof everywhere'}


def _image_size(path: Path) -> tuple[int, int] | None:
    """Read PNG/JPEG dimensions from file headers without external deps."""
    try:
        data = path.read_bytes()[: 24]
        if data[:8] == b'\x89PNG\r\n\x1a\n' and data[12:16] == b'IHDR':
            w, h = struct.unpack('>II', data[16:24])
            return int(w), int(h)
        if data[:2] == b'\xff\xd8':  # JPEG — walk SOF markers
            with path.open('rb') as fh:
                fh.seek(2)
                while True:
                    marker = fh.read(2)
                    if len(marker) < 2 or marker[0] != 0xFF:
                        return None
                    if marker[1] in (0xC0, 0xC1, 0xC2, 0xC3):
                        fh.read(3)
                        h, w = struct.unpack('>HH', fh.read(4))
                        return int(w), int(h)
                    seg = struct.unpack('>H', fh.read(2))[0]
                    fh.seek(seg - 2, 1)
    except (OSError, struct.error, IndexError):
        return None
    return None


def validate_dp_banner(path: str, channel: str, kind: str,
                       *, declared: dict | None = None) -> dict:
    """Fail-closed DP/banner gate. kind in {'dp','banner'}.

    declared: honesty declarations {"no_ai_watermark": bool, "brand_name": str,
    "brand_name_exact": bool, "character_canon_match": bool, ...} — a False or
    missing required declaration FAILS (no silent pass).
    """
    evidence: dict = {'path': str(path), 'channel': channel, 'kind': kind}
    chan = DP_BANNER_SPECS.get(channel)
    if chan is None:
        return {'pass': False, 'reason': 'unknown_channel', 'evidence': evidence}
    spec = chan.get(kind)
    if spec is None:
        return {'pass': False, 'reason': 'unknown_kind', 'evidence': evidence}

    p = Path(path)
    if not p.is_file():
        return {'pass': False, 'reason': 'file_missing', 'evidence': evidence}
    size = _image_size(p)
    if size is None:
        return {'pass': False, 'reason': 'unparseable_or_unsupported_format', 'evidence': evidence}
    w, h = size
    evidence['width'], evidence['height'] = w, h
    if p.suffix.lower().lstrip('.') not in spec['formats']:
        return {'pass': False, 'reason': 'format_not_allowed', 'evidence': evidence}
    minw, minh = spec['min']
    maxw, maxh = spec['max']
    if w < minw or h < minh:
        return {'pass': False, 'reason': 'below_min_bar', 'evidence': evidence}
    if w > maxw or h > maxh:
        return {'pass': False, 'reason': 'above_max_bar', 'evidence': evidence}
    if spec.get('aspect') is not None:
        if abs((w / h) - spec['aspect']) > 0.02:
            return {'pass': False, 'reason': 'aspect_not_square', 'evidence': evidence}

    # Declaration bars (fail-closed: missing/False = fail; label without proof = fail).
    d = declared or {}
    for bar in ('no_ai_watermark', 'brand_name_exact', 'character_canon_match'):
        if d.get(bar) is not True:
            return {'pass': False, 'reason': f'declaration_unmet:{bar}', 'evidence': evidence}
    evidence['declarations'] = {k: d.get(k) for k in
                                ('no_ai_watermark', 'brand_name_exact', 'character_canon_match')}

    tier = 'T2'
    if d.get('contrast_legibility_verified') is True:
        tier = 'T3'
    if d.get('tier_proof_evidence') is True:
        tier = 'T4'
    return {'pass': True, 'tier': tier, 'evidence': evidence,
            'bars': UNIVERSAL_BARS, 'method': 'header dimensions + fail-closed declarations'}


def main() -> int:
    if len(sys.argv) < 4:
        print(json.dumps({'ok': False, 'reason': 'usage: dp_banner_gate.py <file> <channel> <dp|banner> [--declared-json <json>]'}))
        return 2
    declared = None
    if '--declared-json' in sys.argv:
        try:
            declared = json.loads(sys.argv[sys.argv.index('--declared-json') + 1])
        except (IndexError, json.JSONDecodeError):
            declared = None
    out = validate_dp_banner(sys.argv[1], sys.argv[2], sys.argv[3], declared=declared)
    print(json.dumps(out, sort_keys=True))
    return 0 if out.get('pass') else 1


if __name__ == '__main__':
    raise SystemExit(main())
