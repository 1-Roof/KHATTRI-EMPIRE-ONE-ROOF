#!/usr/bin/env python3
"""Unified Studio Visuals, Local Neural Voice (Kokoro-ONNX + Edge-TTS) & Viral Captions.

Replaces plain Pillow boxes, choppy captions, and robotic gTTS with:
  1. Local CPU neural studio TTS via `kokoro-onnx` (auto-cached from GitHub
     Releases `model-files-v1.1`, zero API keys, zero 403 blocking) with
     `edge-tts` Multilingual Neural prosody fallback — never silently
     downgrading to robotic `gTTS` in production.
  2. Real photorealistic / cinematic shot artwork fetched per-shot from
     zero-key public generators/archives (Pollinations Flux + NASA Image API +
     Wikimedia Commons), strictly validated for non-blank variance & resolution,
     with smooth 24fps Lanczos Ken Burns motion & cross-dissolve blending.
  3. Clean, human-readable, speech-weighted 3–4 word kinetic subtitles with
     clause-aware grouping (zero mid-word slicing or markdown bullet clutter).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

KOKORO_RELEASE_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"
KOKORO_MODEL_NAME = "kokoro-v1.0.int8.onnx"
KOKORO_VOICES_NAME = "voices-v1.0.bin"

# CH1's owner-selected voice variation, transcribed verbatim from the owner's
# own lock record `CH1-VOICE-A-LOCK.json` (Dropbox
# /TRILL-IMMORTAL-ECOSYSTEM-BRAIN/04-channel-firewalls/CH1-unfortunatelyhuman/01-YouTube/,
# sha256 0751f501...17c9, drive_id 1_8iBI0JbKrTIf4Xjiz9CkRW9OpuWN7SD).
#
# The owner approved ONE variation by ear: speed 0.9, pitch_ratio 0.98, a 0.26 s
# inter-sentence gap, the per-sentence pitch shift
# "asetrate=23520,aresample=24000,atempo=1.020408163" and the mastering chain
# "highpass 45 Hz; 100 Hz EQ +2.8 dB; compressor 3:1; -14 LUFS, TP -2 dB;
# 44100 Hz stereo". Before this, the code ran a DIFFERENT variation (speed 0.96,
# no pitch shift, 0.18 s gap, 75 Hz highpass with a 3.2 kHz presence boost), so
# every CH1 render was a voice the owner never picked. Re-rendering changes the
# audio, which changes the video sha256, so this also stops a previously shipped
# take from being re-sent as if it were new.
CH1_LOCKED_VOICE_RECIPE: dict[str, Any] = {
    "voice": "am_onyx",
    "speed": 0.9,
    "lang": "en-us",
    "pitch_ratio": 0.98,
    "inter_sentence_gap_seconds": 0.26,
    # Applied per sentence, before the sentences are concatenated.
    "pitch_processing": "asetrate=23520,aresample=24000,atempo=1.020408163",
    # Applied once to the assembled narration.
    "mastering": "highpass=f=45,equalizer=f=100:width_type=q:width=1.0:g=2.8,"
                 "acompressor=threshold=-20dB:ratio=3:attack=10:release=110:makeup=2dB",
    "loudness_target_lufs": -14,
    "true_peak_db": -2.0,
    "sample_rate": 44100,
    "channels": 2,
}

CHANNEL_KOKORO_PROFILES: dict[str, dict[str, Any]] = {
    "ch1": dict(CH1_LOCKED_VOICE_RECIPE),
    "ch3": {"voice": "am_michael", "speed": 1.04, "lang": "en-us"},
    "instagram": {"voice": "af_heart", "speed": 1.07, "lang": "en-us"},
    "facebook": {"voice": "af_bella", "speed": 1.04, "lang": "en-us"},
}

CHANNEL_EDGE_PROFILES: dict[str, dict[str, Any]] = {
    "ch1": {
        "voices": ("en-US-AndrewMultilingualNeural", "en-US-BrianMultilingualNeural", "en-US-GuyNeural"),
        "rate": "-4%",
        "pitch": "-4Hz",
    },
    "ch3": {
        "voices": ("en-US-BrianMultilingualNeural", "en-US-GuyNeural", "en-GB-RyanNeural"),
        "rate": "+4%",
        "pitch": "+0Hz",
    },
    "instagram": {
        "voices": ("en-US-AvaMultilingualNeural", "en-IN-NeerjaNeural", "en-US-EmmaMultilingualNeural"),
        "rate": "+5%",
        "pitch": "+1Hz",
    },
    "facebook": {
        "voices": ("en-US-AvaMultilingualNeural", "en-US-AndrewMultilingualNeural"),
        "rate": "+2%",
        "pitch": "+0Hz",
    },
}

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)

_WS_RE = re.compile(r"\s+")
_BULLET_LINE_RE = re.compile(r"(?m)^\s*[-*•]+\s+")


def load_bold_font(size: int):
    from PIL import ImageFont

    for candidate in FONT_CANDIDATES:
        if os.path.isfile(candidate):
            try:
                return ImageFont.truetype(candidate, size=size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


_MONTHS_SPEECH = {m: full for m, full in [
    ("Jan", "January"), ("Feb", "February"), ("Mar", "March"), ("Apr", "April"),
    ("Jun", "June"), ("Jul", "July"), ("Aug", "August"), ("Sep", "September"),
    ("Sept", "September"), ("Oct", "October"), ("Nov", "November"), ("Dec", "December")]}
_DATE_RE = re.compile(
    r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b")
_DATE_DMY_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(January|February|March|April|May|June|July|August|September|October|November|December),?\s+(\d{4})\b")


def _year_to_words(y: int) -> str:
    if 1000 <= y <= 1999:
        head, tail = divmod(y, 100)
        return f"{head} {tail:02d}".replace(" 0", " oh ") if tail < 10 else f"{head} {tail}"
    if 2000 <= y <= 2009:
        return f"two thousand {y - 2000}" if y > 2000 else "two thousand"
    head, tail = divmod(y, 100)
    return f"{head} {tail:02d}".replace(" 0", " oh ") if tail < 10 else f"{head} {tail}"


def _expand_dates_for_speech(txt: str) -> str:
    """Speak dates and web domains naturally (fixes TTS garbles like '19004', 'deck 20, 194')."""
    def _mdy(m: re.Match) -> str:
        month = _MONTHS_SPEECH.get(m.group(1).title(), m.group(1))
        return f"{month} {int(m.group(2))}, {_year_to_words(int(m.group(3)))}"
    def _dmy(m: re.Match) -> str:
        return f"{m.group(2)} {int(m.group(1))}, {_year_to_words(int(m.group(3)))}"
    txt = _DATE_RE.sub(_mdy, txt)
    txt = _DATE_DMY_RE.sub(_dmy, txt)
    txt = re.sub(r"\b([A-Za-z0-9-]+)\.(com|org|net|io|gov|edu)\b", r"\1 dot \2", txt)
    return txt


def clean_spoken_text(text: str) -> str:
    """Turn markdown/draft strings into clean, natural spoken prose."""
    txt = _BULLET_LINE_RE.sub("", text or "")
    txt = txt.replace("--", ", ").replace("—", ", ").replace("**", "").replace("__", "")
    txt = txt.replace("`", "")
    txt = _expand_dates_for_speech(txt)
    txt = _WS_RE.sub(" ", txt).strip()
    return txt


_META_PREFIX_RE = re.compile(
    r"(?i)\b(?:source|log)\s*:\s*|\b(?:core finding|primary source verified|verified source log)\b\s*[-—:]*\s*"
)


def clean_display_text(text: str) -> str:
    """Clean text for on-screen titles/captions (zero markdown bullets, raw dashes, or meta-tags)."""
    txt = _BULLET_LINE_RE.sub("", text or "")
    txt = _META_PREFIX_RE.sub("", txt)
    txt = txt.replace("--", " — ").replace("**", "").replace("__", "")
    txt = _WS_RE.sub(" ", txt).strip(" -—:")
    return txt


def smart_clip(text: str, max_chars: int) -> str:
    """Clip cleanly on a word/sentence boundary without slicing a word in half."""
    cleaned = clean_display_text(text)
    if len(cleaned) <= max_chars:
        return cleaned
    clipped = cleaned[:max_chars].rsplit(" ", 1)[0].rstrip(",;:- ")
    return clipped if clipped else cleaned[:max_chars].strip()


def ffmpeg_exe() -> str | None:
    try:
        import imageio_ffmpeg  # type: ignore

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:
        pass
    import shutil

    return shutil.which("ffmpeg")


def _kokoro_cache_dir() -> Path:
    env_dir = os.environ.get("KOKORO_CACHE_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return Path.home() / ".cache" / "khattri-studio" / "kokoro"


def _download_file(
    url: str,
    dest: Path,
    *,
    min_bytes: int = 1024,
    timeout: float = 600.0,
    attempts: int = 2,
) -> bool:
    # The Kokoro model alone is ~300 MB from a GitHub release; the old 120s
    # budget with a single try made CH3 renders fail with
    # tts_required_but_unavailable whenever the CDN was slow (runs
    # 49284792549 / 49291508704, 2026-12-14). One retry at a generous
    # timeout turns a transient stall into a success.
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and dest.stat().st_size >= min_bytes:
        return True
    tmp = dest.with_name(f".{dest.name}.tmp.{os.getpid()}")
    for _attempt in range(max(1, attempts)):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "KhattriEmpireStudio/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if getattr(resp, "status", 200) != 200:
                    continue
                with tmp.open("wb") as handle:
                    while True:
                        chunk = resp.read(262144)
                        if not chunk:
                            break
                        handle.write(chunk)
            if tmp.stat().st_size < min_bytes:
                tmp.unlink(missing_ok=True)
                continue
            tmp.replace(dest)
            return True
        except Exception:
            tmp.unlink(missing_ok=True)
            continue
    return False


def _ensure_kokoro_models() -> tuple[Path, Path] | None:
    cache = _kokoro_cache_dir()
    model_path = cache / KOKORO_MODEL_NAME
    voices_path = cache / KOKORO_VOICES_NAME
    ok_model = _download_file(f"{KOKORO_RELEASE_BASE}/{KOKORO_MODEL_NAME}", model_path, min_bytes=20_000_000)
    ok_voices = _download_file(f"{KOKORO_RELEASE_BASE}/{KOKORO_VOICES_NAME}", voices_path, min_bytes=1_000_000)
    if ok_model and ok_voices:
        return model_path, voices_path
    return None


_KOKORO_INSTANCE: Any = None


def _get_kokoro_engine():
    global _KOKORO_INSTANCE  # noqa: PLW0603
    if _KOKORO_INSTANCE is not None:
        return _KOKORO_INSTANCE
    try:
        from kokoro_onnx import Kokoro  # type: ignore
    except ImportError:
        return None
    paths = _ensure_kokoro_models()
    if paths is None:
        return None
    model_path, voices_path = paths
    _KOKORO_INSTANCE = Kokoro(str(model_path), str(voices_path))
    return _KOKORO_INSTANCE


def _master_voice_file(
    raw_audio: Path,
    out_path: Path,
    ffmpeg: str,
    *,
    profile: dict[str, Any] | None = None,
) -> None:
    """Master the raw narration to broadcast level.

    A channel profile may pin the exact owner-approved chain ("mastering") and
    output format ("sample_rate", "channels"). When it does, that chain is used
    verbatim; otherwise the generic clean-broadcast chain applies. CH1's pin
    exists because the owner approved one specific variation by ear.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prof = profile or {}
    af = prof.get("mastering") or (
        "highpass=f=75,equalizer=f=3200:width_type=q:width=1.2:g=2.5,"
        "acompressor=threshold=-20dB:ratio=2.8:attack=10:release=110:makeup=2dB"
    )
    sample_rate = int(prof.get("sample_rate") or 48000)
    channels = int(prof.get("channels") or 2)
    cmd = [ffmpeg, "-y", "-i", str(raw_audio), "-af", af, "-ar", str(sample_rate), "-ac", str(channels)]
    if out_path.suffix.lower() == ".mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", "192k"]
    else:
        cmd += ["-c:a", "pcm_s16le"]
    cmd.append(str(out_path))
    subprocess.run(cmd, check=True, capture_output=True)


def _kokoro_synthesize(text: str, out_path: Path, *, channel: str, voice_override: str | None = None) -> str | None:
    kokoro = _get_kokoro_engine()
    if kokoro is None:
        return None
    ff = ffmpeg_exe()
    if not ff:
        return None
    prof = CHANNEL_KOKORO_PROFILES.get(channel.lower(), CHANNEL_KOKORO_PROFILES["ch3"])
    voice = voice_override or prof["voice"]
    speed = float(prof.get("speed", 1.0))
    lang = str(prof.get("lang", "en-us"))
    # A channel may pin the owner-chosen pitch shift and sentence gap exactly.
    # When it does, use them instead of the generic defaults, so a render really
    # is the variation the owner approved by ear.
    pitch_processing = prof.get("pitch_processing")
    gap_seconds = float(prof.get("inter_sentence_gap_seconds", 0.18))

    # Split long scripts by sentence so Kokoro keeps crisp prosody and memory bounded
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    if not sentences:
        return None

    import numpy as np

    pcm_chunks: list[Any] = []
    sr_out = 24000
    pause_samples = int(gap_seconds * sr_out)
    silence = np.zeros(pause_samples, dtype=np.float32)
    for idx, sent in enumerate(sentences):
        samples, sr = kokoro.create(sent, voice=voice, speed=speed, lang=lang)
        sr_out = int(sr)
        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        if arr.size:
            pcm_chunks.append(arr)
            if idx < len(sentences) - 1:
                pcm_chunks.append(silence)
    if not pcm_chunks:
        return None
    merged = np.concatenate(pcm_chunks)
    pcm16 = np.clip(merged * 32767.0, -32767, 32767).astype(np.int16)

    with tempfile.TemporaryDirectory() as tmp:
        raw_wav = Path(tmp) / "kokoro_raw.wav"
        with wave.open(str(raw_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr_out)
            wf.writeframes(pcm16.tobytes())
        if pitch_processing:
            shifted = Path(tmp) / "kokoro_pitched.wav"
            subprocess.run(
                [ff, "-y", "-i", str(raw_wav), "-af", pitch_processing, str(shifted)],
                check=True,
                capture_output=True,
            )
            raw_wav = shifted
        _master_voice_file(raw_wav, out_path, ff, profile=prof)
    if out_path.is_file() and out_path.stat().st_size > 1024:
        return f"kokoro_onnx:{voice}"
    return None


async def _edge_tts_save_prosody(text: str, voice: str, out_mp3: Path, *, rate: str = "+0%", pitch: str = "+0Hz") -> None:
    import edge_tts  # type: ignore

    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    await comm.save(str(out_mp3))


def synthesize_studio_speech(
    text: str,
    out_path: Path,
    *,
    channel: str = "ch3",
    voice_override: str | None = None,
    edge_voices: tuple[str, ...] | None = None,
    allow_gtts: bool = False,
    exact_provider_id: str | None = None,
) -> dict[str, Any]:
    """Synthesize clean human-sounding studio speech -> out_path (.wav or .mp3).

    Order:
      1. Local neural `kokoro-onnx` (zero 403/network dependency after model cache)
      2. Online `edge-tts` Multilingual Neural voices with channel prosody
      3. Refuses robotic `gTTS` unless `allow_gtts=True` is explicitly passed.
    """
    spoken = clean_spoken_text(text)
    if not spoken:
        return {"ok": False, "reason": "empty_spoken_text"}

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ch_key = channel.lower()

    # An owner-locked render is a hard provider pin, not a preference. Remove
    # any stale output first and never fall through to Edge-TTS or gTTS when
    # the exact provider is unavailable or reports a different identity.
    if exact_provider_id is not None:
        match = re.fullmatch(r"kokoro_onnx:([A-Za-z0-9_-]{1,80})", exact_provider_id)
        if match is None:
            return {"ok": False, "reason": "unsupported_exact_provider_id"}
        out_path.unlink(missing_ok=True)
        err_path = Path.cwd() / "state" / "ch3-tts-last-error.json"
        if os.environ.get("GITHUB_ACTIONS") == "true":
            # Cleared at the start of every exact-voice attempt; presence
            # after a run means the last attempt failed. Ships to main via
            # the persist step (state/), so the cause survives even when
            # every runner log channel is truncated or unreachable.
            err_path.unlink(missing_ok=True)

        def _record_exact_failure(
            reason: str, detail: str = "", provider: str | None = None
        ) -> dict[str, Any]:
            # CI-only breadcrumb: the engine collapses this dict into
            # `tts_required_but_unavailable`, which hid the real cause on
            # run 49306280106. No-op outside GitHub Actions so local
            # renders never pollute state/.
            if os.environ.get("GITHUB_ACTIONS") == "true":
                try:
                    import time as _time  # local: enclosing scope binds `time`

                    payload = {
                        "schema": "CH3_TTS_LAST_ERROR_V1",
                        "reason": reason,
                        "detail": str(detail)[:400],
                        "provider_expected": exact_provider_id,
                        "provider_actual": provider,
                        "at_unix": _time.time(),
                    }
                    err_path.parent.mkdir(parents=True, exist_ok=True)
                    err_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
                except Exception as write_exc:  # noqa: BLE001 - diagnostics never break synthesis
                    try:
                        import sys as _sys

                        print(
                            f"::warning::tts breadcrumb write failed: "
                            f"{type(write_exc).__name__}: {write_exc}"[:400],
                            file=_sys.stderr,
                        )
                    except Exception:  # noqa: BLE001
                        pass
                try:
                    import sys as _sys

                    print(
                        f"::warning::studio exact-voice failure: {reason} {detail}"[:480],
                        file=_sys.stderr,
                    )
                except Exception:  # noqa: BLE001
                    pass
            result: dict[str, Any] = {"ok": False, "reason": reason}
            if reason == "exact_voice_unavailable_or_mismatch":
                result["provider"] = provider
            return result

        provider = None
        try:
            provider = _kokoro_synthesize(
                spoken, out_path, channel=ch_key, voice_override=match.group(1)
            )
        except Exception as exc:  # noqa: BLE001 - exact voice failure is fail-closed
            out_path.unlink(missing_ok=True)
            return _record_exact_failure(
                f"exact_voice_synthesis_failed:{type(exc).__name__}", str(exc)
            )
        if provider != exact_provider_id or not out_path.is_file() or out_path.stat().st_size < 1024:
            out_path.unlink(missing_ok=True)
            return _record_exact_failure(
                "exact_voice_unavailable_or_mismatch",
                f"provider={provider!r} file={'ok' if out_path.is_file() else 'missing'}",
                provider,
            )
        return {
            "ok": True,
            "path": str(out_path),
            "provider": provider,
            "actual_voice_id": provider,
            "bytes": out_path.stat().st_size,
        }

    # 1. Local neural Kokoro-ONNX (unlocked legacy path)
    try:
        provider = _kokoro_synthesize(spoken, out_path, channel=ch_key, voice_override=voice_override)
        if provider:
            return {"ok": True, "path": str(out_path), "provider": provider, "bytes": out_path.stat().st_size}
    except Exception:
        pass

    # 2. Edge-TTS Multilingual Neural voices
    ff = ffmpeg_exe()
    eprof = CHANNEL_EDGE_PROFILES.get(ch_key, CHANNEL_EDGE_PROFILES["ch3"])
    candidates = edge_voices or eprof["voices"]
    rate = str(eprof.get("rate", "+0%"))
    pitch = str(eprof.get("pitch", "+0Hz"))
    last_err = ""
    with tempfile.TemporaryDirectory() as tmp:
        raw_mp3 = Path(tmp) / "edge_raw.mp3"
        for cand in candidates:
            for attempt in range(2):
                try:
                    raw_mp3.unlink(missing_ok=True)
                    asyncio.run(_edge_tts_save_prosody(spoken, cand, raw_mp3, rate=rate, pitch=pitch))
                    if raw_mp3.is_file() and raw_mp3.stat().st_size >= 1024:
                        if ff:
                            _master_voice_file(raw_mp3, out_path, ff)
                        elif out_path.suffix.lower() == ".mp3":
                            out_path.write_bytes(raw_mp3.read_bytes())
                        if out_path.is_file() and out_path.stat().st_size >= 1024:
                            return {
                                "ok": True,
                                "path": str(out_path),
                                "provider": f"edge_tts:{cand}",
                                "bytes": out_path.stat().st_size,
                            }
                except Exception as exc:
                    last_err = f"{type(exc).__name__}:{exc}"
                    if attempt == 0:
                        import time

                        time.sleep(0.4)

    # 3. Optional explicit-only fallback (disabled by default in production)
    if allow_gtts and ff:
        try:
            from gtts import gTTS  # type: ignore

            with tempfile.TemporaryDirectory() as tmp:
                g_mp3 = Path(tmp) / "gtts_raw.mp3"
                gTTS(text=spoken, lang="en", tld="com", slow=False).save(str(g_mp3))
                if g_mp3.is_file() and g_mp3.stat().st_size >= 512:
                    _master_voice_file(g_mp3, out_path, ff)
                    if out_path.is_file() and out_path.stat().st_size >= 1024:
                        return {
                            "ok": True,
                            "path": str(out_path),
                            "provider": "gtts:en",
                            "bytes": out_path.stat().st_size,
                        }
        except Exception as exc:
            last_err = f"{last_err};gtts:{type(exc).__name__}"

    return {"ok": False, "reason": f"neural_tts_unavailable:{last_err or 'no_engine'}"}


def _validate_and_fit_image(raw_bytes: bytes, out_path: Path, width: int, height: int) -> bool:
    """Ensure downloaded bytes are a real, sharp, non-blank image and fit cleanly."""
    import io
    from PIL import Image, ImageOps, ImageStat

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            rgb = img.convert("RGB")
            if min(rgb.size) < 320:
                return False
            stat = ImageStat.Stat(rgb.convert("L"))
            if float(stat.stddev[0]) < 12.0:
                return False
            fitted = ImageOps.fit(rgb, (width, height), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
            out_path.parent.mkdir(parents=True, exist_ok=True)
            fitted.save(out_path, format="PNG")
            return out_path.is_file() and out_path.stat().st_size > 10_000
    except Exception:
        return False


# --- bounded fetch diagnostics -------------------------------------------
# The fetchers return None for every failure mode, which is right for callers
# but leaves the produce annotation saying only "the scene fell back" with no
# way to tell a timeout from an empty search from a rejected image. Failures
# append here (GIL-safe) and the assembler drains them into one ::notice so
# the next red run explains itself.
_FETCH_FAILURES: list[str] = []


def _note_fetch_failure(tag: str) -> None:
    _FETCH_FAILURES.append(tag)
    if len(_FETCH_FAILURES) > 60:
        del _FETCH_FAILURES[:30]


def take_fetch_failures() -> list[str]:
    """Drain recorded fetch-failure reasons since the last call."""
    drained = list(_FETCH_FAILURES)
    del _FETCH_FAILURES[:]
    return drained


# Pollinations' free tier now answers http402 (PAYMENT REQUIRED) for nearly
# every request (run49529470141: ten 402s against one success -- the paywall
# is the steady state). The verdict is deterministic within a process, so
# once seen every later call short-circuits instead of re-asking a paywalled
# endpoint; scenes go straight to the editorial legs below, which is where
# the real photographs come from anyway. Reset only by starting a new run.
_POLLINATIONS_PAYWALLED = False


# Owner direction 2026-12-15: CH3 presents space stories with original
# anime-inspired visuals where suitable (the real story photo stays the
# fact anchor; scene shots may take the anime treatment). "Original" =
# no artist/style-name prompts, no text -- just the style qualities.
_POLLINATIONS_STYLE_TAILS: dict[str, str] = {
    "photoreal": (
        "photorealistic cinema photography, dramatic atmospheric lighting, "
        "shallow depth of field, ultra sharp 8k, no text, no words, no letters, no watermark"
    ),
    "anime_inspired": (
        "original anime-inspired illustration, cel shading, clean line art, "
        "vibrant cosmic palette, cinematic composition, no text, no words, "
        "no letters, no watermark"
    ),
    "memoria_noir": (
        "dark psychological thriller cinematic 3D CGI animation, Autodesk Maya style, "
        "dramatic volumetric lighting, deep chiaroscuro shadows, high atmospheric tension, "
        "hyper-detailed cinematic composition, no text, no words, no letters, no watermark"
    ),
}


def _fetch_pollinations_image(
    prompt: str,
    width: int,
    height: int,
    seed: int,
    timeout: float = 45.0,
    *,
    visual_style: str = "photoreal",
) -> bytes | None:
    #45s not24s: a768x1344 Flux generation routinely exceeds24s when the
    # batch is warm and the provider is queueing, and a timeout here does not
    # read as "slow" downstream -- it reads as no image, and the scene goes
    # to the synthetic plate the variety gate refuses.
    # Keep aspect ratio exact while asking Flux for crisp 768-side generation
    global _POLLINATIONS_PAYWALLED
    if _POLLINATIONS_PAYWALLED:
        return None
    if height > width:
        gw, gh = 768, 1344
    elif width > height:
        gw, gh = 1344, 768
    else:
        gw, gh = 1024, 1024
    style_tail = _POLLINATIONS_STYLE_TAILS.get(
        visual_style, _POLLINATIONS_STYLE_TAILS["photoreal"]
    )
    full_prompt = f"{prompt.strip()}, {style_tail}"
    q = urllib.parse.quote(full_prompt, safe="")
    url = f"https://image.pollinations.ai/prompt/{q}?model=flux&width={gw}&height={gh}&seed={seed}&nologo=true&enhance=true"
    req = urllib.request.Request(url, headers={"User-Agent": "KhattriEmpireStudio/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if status != 200:
                _note_fetch_failure(f"pollinations:http{status}")
                return None
            ctype = str(resp.headers.get("Content-Type") or "").lower()
            if ctype and "image/" not in ctype:
                _note_fetch_failure(f"pollinations:ctype:{ctype[:30]}")
                return None
            data = resp.read(16_000_000)
            if len(data) <= 8192:
                _note_fetch_failure(f"pollinations:tiny:{len(data)}")
                return None
            return data
    except urllib.error.HTTPError as exc:
        _note_fetch_failure(f"pollinations:http{exc.code}")
        if exc.code == 402:
            _POLLINATIONS_PAYWALLED = True
        return None
    except Exception as exc:
        _note_fetch_failure(f"pollinations:{type(exc).__name__}")
        return None


def _nasa_query_ladder(query: str) -> list[str]:
    """Search phrases from the full headline down to its content words.

    NASA's search ANDs every term (the same trap Openverse has): run
    49537988259 asked for the whole APOD headline -- date, dash, "#Shorts"
    included -- and got nasa:no_candidates twice, while "Filaments Rotating
    Sun" matches the very image the story is about. The full query stays
    first so the happy path never changes.
    """
    words = [w for w in str(query or "").split() if w]
    if not words:
        return []
    ladder: list[str] = [" ".join(words)]
    content = [
        w for w in words
        if w.casefold() not in _OPENVERSE_STOPWORDS
        and not w.isdigit()
        and not w.startswith("#")
        and w.strip(".,;:!?–—-")
    ]
    if len(content) > 5:
        ladder.append(" ".join(content[:5]))
    if len(content) >= 3:
        ladder.append(" ".join(content[-3:]))
    elif content and content[0].casefold() != ladder[0].casefold():
        ladder.append(" ".join(content))
    seen: set[str] = set()
    out: list[str] = []
    for item in ladder:
        key = item.casefold()
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _fetch_nasa_image(query: str, timeout: float = 15.0, variant: int = 0) -> bytes | None:
    items: list[Any] = []
    try:
        for rung in _nasa_query_ladder(query) or [""]:
            q = urllib.parse.quote(rung.strip()[:120], safe="")
            api_url = f"https://images-api.nasa.gov/search?q={q}&media_type=image"
            req = urllib.request.Request(api_url, headers={"User-Agent": "KhattriEmpireStudio/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                doc = json.loads(resp.read().decode("utf-8"))
            items = ((doc.get("collection") or {}).get("items")) or []
            if items:
                break
        if not items:
            _note_fetch_failure("nasa:no_candidates")
            return None
        # Flatten candidates across the whole first page and rotate by
        # variant: a space topic can then fill several shots with different
        # NASA photographs instead of one hero image plus procedural plates
        # (content-hash dedupe would otherwise collapse every repeat to a
        # plate). Same download validator as every other leg.
        hrefs: list[str] = []
        for item in items[:15]:
            for link in item.get("links") or []:
                href = str(link.get("href") or "")
                if href.startswith("https://") and href.lower().endswith((".jpg", ".jpeg", ".png")):
                    hrefs.append(href)
        if not hrefs:
            # Run49534305961 asked NASA for an APOD headline and got nothing
            # back with no trace: every exit of this leg must leave a tag so
            # the ::notice:: annotation names the reason instead of the
            # caller's silent fall-through to procedural plates.
            _note_fetch_failure("nasa:no_image_links")
            return None
        start = variant % len(hrefs)
        last_error = "no_attempt"
        for href in hrefs[start:] + hrefs[:start]:
            try:
                r2 = urllib.request.Request(href, headers={"User-Agent": "KhattriEmpireStudio/1.0"})
                with urllib.request.urlopen(r2, timeout=timeout) as ir:
                    data = ir.read(16_000_000)
                    if len(data) > 12_000:
                        return data
                    last_error = f"tiny:{len(data)}"
            except Exception as exc:  # noqa: BLE001 - one dead candidate must not sink the search
                last_error = type(exc).__name__
        _note_fetch_failure(f"nasa:download_failed:{last_error}")
    except urllib.error.HTTPError as exc:
        _note_fetch_failure(f"nasa:http{exc.code}")
        return None
    except Exception as exc:  # noqa: BLE001
        _note_fetch_failure(f"nasa:{type(exc).__name__}")
        return None
    return None


# Function words a full-text photo search must not be forced to satisfy.
# Openverse matches EVERY term (AND), so a long backdrop phrase like "lone
# silhouette standing under flickering streetlight raining alley" needs all
# seven words in one document's title/description/tags -- on the
# CC0/public-domain subset that combination matches nothing at all (run
# 49165512866: fourteen openverse:empty_results in a row,7/8 scenes then
# refused by the variety gate). Probed live against the API on2026-12-13:
# the six-word phrase returns result_count=0, "lone silhouette" returns52
# (top hit literally "distant shot lone silhouette standing"), and
# "streetlight alley" returns15 (top hit a foggy backstreet with both tags).
# So the ladder below walks full phrase -> first two subject words -> last
# two setting words, and a long phrase degrades into a short one instead of
# into a procedural plate.
_OPENVERSE_STOPWORDS = frozenset({
    "a", "an", "the", "in", "on", "of", "with", "under", "over", "at", "by",
    "to", "from", "into", "onto", "through", "while", "as", "and", "or",
})


def _openverse_query_ladder(q: str) -> list[str]:
    """Search phrases from the full query down to two-word windows.

    Order: the original query first (callers and tests see no change in the
    happy path), then the first two content words (the photo subject, e.g.
    "lone silhouette"), then the last two (the setting, e.g. "raining
    alley"). Duplicates are dropped, so short queries collapse to one entry.
    """
    words = [w for w in str(q or "").split() if w]
    if not words:
        return []
    ladder: list[str] = [" ".join(words)]
    core = [w for w in words if w.casefold() not in _OPENVERSE_STOPWORDS]
    if not core:
        core = words
    if len(core) >= 2:
        ladder.append(" ".join(core[:2]))
        ladder.append(" ".join(core[-2:]))
    elif core:
        ladder.append(core[0])
    seen: set[str] = set()
    out: list[str] = []
    for item in ladder:
        key = item.casefold()
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


# The only marks this pipeline may use: no attribution burden, no account,
# no licence fee. Enforced client-side on the returned field (see
# _fetch_openverse_image) -- a missing or unfamiliar license is NOT cleared.
_OPENVERSE_LAWFUL_LICENSES = frozenset({"cc0", "pdm"})


def _openverse_lawful(pick: Any) -> bool:
    """True only for CC0 / public-domain Openverse results (fail-closed)."""
    if not isinstance(pick, dict):
        return False
    return str(pick.get("license") or "").strip().casefold() in _OPENVERSE_LAWFUL_LICENSES


def _fetch_openverse_image(query: str, variant: int = 0, timeout: float = 20.0) -> bytes | None:
    """Real, freely-licensed photographs from the Openverse API (no key).

    The CH1 owner banned Wikimedia Commons outright ("wikimedia chiii ...
    channel kharab karega") and Pollinations is paywalled (http402), so the
    scene pipeline needs a real-photo leg that is free, needs no account, and
    carries no attribution burden: only CC0 and public-domain marks are
    accepted. Enforcement is client-side on each result's own `license`
    field (fail-closed on a missing/unrecognised license), NOT the
    server-side `license` filter param: the 2026-12-25 CH1 produce diag
    measured `result_count=0` on every ladder rung with the server filter
    in place (7/8 long scenes missed -> single-picture QC refusal), while
    the phrases themselves are ordinary photo subjects. Same accepted
    rights set, no dependence on server filter semantics. `variant`
    rotates which acceptable result is taken so
    consecutive scenes built on the same backdrop still get different
    photographs instead of the first one every time. Every candidate goes
    through the same download validator as the other legs.

    The query walks `_openverse_query_ladder`: an empty answer for the full
    phrase re-asks with a shorter one before the scene is declared missing,
    and a total miss records WHICH phrase and WHAT count came back so the
    next red run says more than "empty".
    """
    q = " ".join(str(query or "").split())
    if not q:
        return None
    results: list[Any] = []
    last_evidence = ""
    saw_results = False
    for search_q in _openverse_query_ladder(q):
        # No server-side license param: rights are enforced on the returned
        # `license` field below (_openverse_lawful), and page_size40 keeps a
        # lawful pool available after that client-side filter.
        params = urllib.parse.urlencode({
            "q": search_q[:120],
            "page_size": "40",
            "mature": "false",
        })
        api_url = f"https://api.openverse.org/v1/images/?{params}"
        try:
            req = urllib.request.Request(api_url, headers={"User-Agent": "KhattriEmpireStudio/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                doc = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - a missing source is an honest miss
            _note_fetch_failure(f"openverse:http{getattr(exc, 'code', 0) or 'x'}")
            return None
        chunk = doc.get("results") if isinstance(doc, dict) else None
        count = doc.get("result_count") if isinstance(doc, dict) else "?"
        lawful = [p for p in chunk if _openverse_lawful(p)] if isinstance(chunk, list) else []
        saw_results = saw_results or bool(chunk)
        if lawful:
            results = lawful
            break
        last_evidence = f"q={search_q[:40]!r} rc={count} lawful=0"
    if not results:
        # Results arrived but none carried a usable mark: say so instead of
        # blaming an empty index -- the fix for each failure is different.
        tag = "openverse:no_cc0_pdm_results" if saw_results else "openverse:empty_results"
        _note_fetch_failure(f"{tag} {last_evidence}".strip())
        return None
    ranked = _rank_openverse_results(results, q)
    if not ranked:
        # Every candidate carried off-domain metadata (flags, politics, war).
        # A psychology scene must never fall back to that class of imagery,
        # so the leg fails closed and the caller's procedural plate renders.
        _note_fetch_failure("openverse:all_rejected_off_domain")
        return None
    subject_rejects = 0
    for offset in range(len(ranked)):
        pick = ranked[(int(variant) + offset) % len(ranked)]
        # Long-query subject gate: ladder-degraded results ("models work" ->
        # fashion models) that mention none of the query's leading content
        # words never reach the download, even when they top the ranking.
        if _editorial_subject_reject(_openverse_candidate_text(pick), q):
            subject_rejects += 1
            continue
        href = str(pick.get("url") or "")
        if not href.startswith("https://"):
            continue
        try:
            r2 = urllib.request.Request(href, headers={"User-Agent": "KhattriEmpireStudio/1.0"})
            with urllib.request.urlopen(r2, timeout=timeout) as ir:
                data = ir.read(16_000_000)
            if len(data) > 12_000:
                return data
        except Exception as exc:  # noqa: BLE001 - try the next candidate
            _note_fetch_failure(f"openverse:img_http{getattr(exc, 'code', 0) or 'x'}")
            continue
    if subject_rejects:
        _note_fetch_failure(f"openverse:all_rejected_no_subject_match {subject_rejects}")
    else:
        _note_fetch_failure("openverse:no_usable_image")
    return None


# Off-domain metadata terms. CH1 scenes are dark-psychology visuals: flags,
# politics and war imagery can never be the right answer, and a loose two-word
# ladder rung once surfaced a national flag inside a psychology short (strip
# inspection,2026-12-14). Whole-word match against title/tags/description
# rejects the candidate outright -- the scene falls back to its procedural
# plate rather than shipping an off-topic photograph.
_OPENVERSE_REJECT_TERMS = frozenset({
    "flag", "flags", "flagpole", "flagstaff", "protest", "protests",
    "protester", "protesters", "riot", "riots", "politics", "political",
    "politician", "politicians", "government", "soldier", "soldiers",
    "war", "wars", "warfare", "battle", "battles", "army", "military",
    "weapon", "weapons", "gun", "guns", "rifle", "rifles", "missile",
    "missiles", "emblem", "anthem", "patriotic", "patriotism",
    "nationalism", "banner", "banners",
})


def _openverse_candidate_score(pick: dict, full_query: str) -> int:
    """-1 = off-domain metadata (reject); otherwise content-word overlap.

    Overlap counts distinct non-stopword query words (length >= 3) found in
    the result's title/tags/description. Candidates with no metadata score 0
    and stay eligible (the API already AND-matched the search phrase), but
    they rank below anything that positively matches the full query, so a
    two-word ladder rung prefers on-topic photographs over incidental ones.
    """
    title = str(pick.get("title") or "")
    description = str(pick.get("description") or "")
    tag_parts: list[str] = []
    for tag in pick.get("tags") or []:
        if isinstance(tag, dict):
            tag_parts.append(str(tag.get("name") or ""))
        else:
            tag_parts.append(str(tag))
    text = " ".join([title, description, *tag_parts]).casefold()
    if text:
        words = set(text.replace("/", " ").replace("-", " ").split())
        if words & _OPENVERSE_REJECT_TERMS:
            return -1
    qwords = {
        w.casefold() for w in str(full_query or "").split()
        if w.casefold() not in _OPENVERSE_STOPWORDS and len(w) >= 3
    }
    if not qwords or not text:
        return 0
    return sum(1 for w in qwords if w in text)


def _rank_openverse_results(results: list[Any], full_query: str) -> list[dict]:
    """Reject off-domain candidates, rank the rest by full-query overlap."""
    scored: list[tuple[int, int, dict]] = []
    for idx, pick in enumerate(results):
        if not isinstance(pick, dict):
            continue
        score = _openverse_candidate_score(pick, full_query)
        if score < 0:
            continue
        scored.append((-score, idx, pick))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [pick for _, _, pick in scored]


# ---------------------------------------------------------------------------
# Subject-anchored relevance for LONG editorial queries (news headlines).
#
# Observed 2026-12-14 on the CH3 Anthropic edition (strip inspection of
# CH3-DAILY-LATEST.mp4, edition22): Pollinations is paywalled, so every scene
# took the editorial legs, the ladder/OR-search degraded the headline
# "Anthropic boss says 'we don't know how' AI models work" into generic
# two-word phrases like "models work", and Openverse/Wikimedia answered with
# street-style FASHION photographs -- three of six sampled shots. Automated
# QC passed; the frames were off-topic. Ranking alone cannot fix this: when
# every candidate is off-topic, best-of-bad still ships.
#
# The rule: a query with >=6 content words carries a clear subject in its
# leading content words. Candidates whose own metadata mentions none of them
# are rejected outright and the leg fails closed (procedural plate / held
# publish beats an off-topic photograph). Short queries (backdrops, two-word
# rungs) keep the old behaviour -- their content words ARE the subject, so a
# subject rule would only mirror the search itself.
# ---------------------------------------------------------------------------
_NASA_SPACE_TERMS = frozenset({
    "space", "nasa", "earth", "orbit", "orbital", "moon", "lunar", "mars",
    "planet", "planets", "galaxy", "galaxies", "nebula", "star", "stars",
    "rocket", "launch", "telescope", "cosmos", "universe", "satellite",
    "astronaut", "comet", "asteroid", "solar", "sky", "weather", "climate",
    "ocean", "volcano", "hurricane", "orion",
    # Run49529470141 shipped four procedural plates on an APOD headline
    # ("Filaments on the Rotating Sun") because neither "sun" nor "apod" was
    # here -- NASA's own picture-of-the-day is the most on-topic image that
    # corpus can return, so the subject gate must not skip it.
    "sun", "apod",
})

_STOP_TOKEN = str.maketrans("", "", ".,;:!?\"'()[]{}")


# "star"/"stars" are the one allowlist word whose everyday sense is NOT
# astronomical: "Movie star spotted at premiere" and "Stock star
# performer rises" both passed the gate (measured 2026-12-15) and would
# pull a random starfield onto entertainment/finance copy. When one of
# these cues is present, the star tokens may not carry the subject check
# on their own -- any other space term ("space station", "telescope")
# still admits the headline through the normal any() path.
_STAR_ENTERTAINMENT_CUES = frozenset({
    "movie", "movies", "film", "films", "actor", "actors",
    "actress", "actresses", "celebrity", "celebrities",
    "premiere", "premieres", "hollywood", "singer", "singers",
    "album", "albums", "grammy", "grammys", "oscar", "oscars",
    "blockbuster", "blockbusters", "musical", "musicals",
    "cast",
    # the "star performer" idiom: measured false positive
    # ("Stock star performer rises" passed the gate on 2026-12-15)
    "stock", "stocks", "earnings", "investor", "investors",
    "portfolio", "nasdaq", "nyse", "dividend", "dividends",
})


# Same polysemy class as star, measured2026-12-15: the noun "launch"
# carries NASA's allowlist while meaning a product/business launch
# ("Product launch event today", "Launch of the new app store" and
# "Quarterly launch schedule announced" all passed). Rocket usage keeps
# working because it never appears with these cues ("Launch pad ready
# for liftoff" stays True; "Rocket launches..." matches on rocket).
_LAUNCH_BUSINESS_CUES = frozenset({
    "product", "products", "startup", "startups", "company", "companies",
    "app", "apps", "service", "services", "platform", "platforms",
    "quarterly", "earnings", "ceo", "founder", "founders", "funding",
    "investor", "investors", "store", "website",
})

# Words whose everyday sense is NOT astronomical: with their cue set in
# the query they may not carry the subject check alone. Any other space
# term ("space station", "telescope", "rocket") still admits the
# headline through the normal any() path.
_WEAK_GATE_WORDS: dict[str, frozenset[str]] = {
    "star": _STAR_ENTERTAINMENT_CUES,
    "stars": _STAR_ENTERTAINMENT_CUES,
    "launch": _LAUNCH_BUSINESS_CUES,
}


def _query_suits_nasa(query: str) -> bool:
    """NASA's corpus is space/earth science; skip it for any other topic.

    Without this, an editorial caller with a non-space headline (the CH3
    pipeline passes the article title) still asks NASA first, and a fuzzy
    space hit on an AI-news scene is just a different flavour of off-topic.
    """
    tokens = [
        w.translate(_STOP_TOKEN).casefold()
        for w in str(query or "").split()
    ]
    token_set = set(tokens)
    for w in tokens:
        if not w:
            continue
        cues = _WEAK_GATE_WORDS.get(w)
        if cues is not None and token_set & cues:
            continue
        if w in _NASA_SPACE_TERMS:
            return True
    return False


# Content words that appear in EVERY topic ("Anime News Network" once
# matched a couple cooking dinner because the candidate text said
# "network"; "news"/"report"/"world" fail the same way). They may never
# carry the subject check on their own -- only real subject words count.
_GENERIC_SUBJECT_TERMS = frozenset({
    "news", "network", "report", "reports", "story", "stories", "world",
    "life", "time", "day", "year", "best", "top", "new", "video", "videos",
    "watch", "look", "evidence", "update", "updates", "press", "media",
    "site", "blog", "post", "page", "channel", "desk", "research",
    "latest", "online", "read", "shows", "show", "set", "run", "big",
    "first", "part", "says", "said", "ask", "asks",
    # Cross-domain words that collide across niches: "Beginner's Guide to
    # Aeronautics" once admitted a gym photograph because its tags said
    # "beginner workout"; "free"/"guide"/"how" fail the same way.
    "beginner", "guide", "how", "what", "when", "where", "why",
    "experts", "expert", "behind", "free", "way", "ways",
    # Numbers and shape/view words are just as cross-domain: an18th-century
    # portrait engraving shipped on edition33 because its tags said "two
    # ladies" while the query subject led with "two tropical cyclones".
    "one", "two", "three", "four", "five", "six", "seven", "eight",
    "nine", "ten", "side", "line", "half", "pair", "group",
    "image", "images", "photo", "photos", "picture", "pictures",
    "portrait", "view",
    # Edition34's strip: a Space Shuttle DISCOVERY photo shipped on "That
    # discovery shifts how experts look at..." (tags literally say
    # "discovery"), storm clouds shipped on the hook because tags said
    # "after the storm", and the CTA subject led with "can you infer".
    # Demonstratives, modals, time words and the channel's own question
    # phrasing never carry a subject either.
    "that", "this", "these", "those", "after", "before", "during",
    "can", "could", "would", "should", "will", "you", "your",
    "infer", "inference", "discovery", "just", "even", "also",
    "full", "other", "others", "reported", "reporting",
})


def _subject_tokens(text: str) -> list[str]:
    """Word tokens for the subject gate, identical on both sides.

    Possessives are trimmed BEFORE punctuation stripping so a query word
    "California's" becomes "california" and can actually match candidate
    text that says "california" (stripping the apostrophe first would
    yield "californias" and never match anything).
    """
    out: list[str] = []
    for w in str(text or "").replace("/", " ").replace("-", " ").split():
        w = re.sub(r"(?i)'s$", "", w.strip())
        token = w.translate(_STOP_TOKEN).casefold()
        if token:
            out.append(token)
    return out


def _subject_stem(token: str) -> str:
    """Trailing-s stem so 'launch' matches 'launches' on either side.

    'es' plurals strip two letters ('launches' -> 'launch'), everything
    else strips one ('models' -> 'model'); both sides use the same
    transform so any consistent pair meets.
    """
    if len(token) > 3:
        if token.endswith("es") and len(token) > 4:
            return token[:-2]
        if token.endswith("s") and not token.endswith("ss"):
            return token[:-1]
    return token


def _editorial_subject_reject(candidate_text: str, full_query: str) -> bool:
    """True = candidate whose text shares no SUBJECT word with the query.

    Three content words are enough to judge (was six: a three-word source
    name like "Anime News Network" used to skip the gate entirely and
    surfaced an unrelated dinner photograph on the anime edition). Generic
    words never carry the check alone -- when the query has specific words,
    the candidate must mention one of those; two-word backdrop rungs stay
    ungated exactly as before. Both sides are stemmed so "launch" meets
    "launches" without loosening the lead-word subject rule that keeps
    ladder-rung coincidences ("models work") out.
    """
    qwords: list[str] = [
        token
        for token in _subject_tokens(full_query)
        if token not in _OPENVERSE_STOPWORDS and len(token) >= 3
    ]
    if len(qwords) < 3:
        return False  # two-word rungs/backdrops: old rules apply unchanged
    specific = [w for w in qwords if w not in _GENERIC_SUBJECT_TERMS]
    subject = {_subject_stem(w) for w in (specific[:3] if specific else qwords[:3])}
    if not subject:
        return False
    text = str(candidate_text or "").casefold()
    if not text.strip():
        # No metadata = nothing to verify the subject against. The old rule
        # ("the search already matched") let unverifiable candidates through
        # on the anime and free-fall editions: an engraving, a surreal art
        # piece and a watermark-branded gym photo all shipped because their
        # candidate text was empty. An unverifiable candidate never outranks
        # the procedural plate on a premium lane -- reject.
        return True
    words = {_subject_stem(w) for w in _subject_tokens(text)}
    words.discard("")
    return not (words & subject)


def _openverse_candidate_text(pick: dict) -> str:
    """Title + description + tags as one searchable string."""
    tag_parts: list[str] = []
    for tag in pick.get("tags") or []:
        if isinstance(tag, dict):
            tag_parts.append(str(tag.get("name") or ""))
        else:
            tag_parts.append(str(tag))
    return " ".join([str(pick.get("title") or ""), str(pick.get("description") or ""), *tag_parts])


_WIKI_SLOT = {"at": 0.0}
_WIKI_MIN_INTERVAL = 1.0
# Live interval the slot waits on: starts at the courtesy minimum and grows
# when the server answers429 (see _wiki_backoff_for_429). Module-level state
# on purpose -- every scene fetch in this process shares one politeness.
_WIKI_RATE = {"interval": _WIKI_MIN_INTERVAL}
# Guards the slot claim so two batch threads cannot wake on the same
# deadline (see _wait_for_wikimedia_slot).
_WIKI_LOCK = threading.Lock()


def _wait_for_wikimedia_slot() -> None:
    """Serialize Wikimedia requests to one per interval -- race-free.

    The old form read `at`, slept, then wrote `at`. The scene batch runs two
    threads (fetch_cinematic_visuals_batch, max_workers=2): both computed the
    same deadline, woke together, and fired together -- the exact collision
    that produced wikimedia:http429 in run49147914442 even while the slot
    was being "honoured". Claiming the next slot under a lock means a waiter
    only starts sleeping after the previous request has actually been sent.
    """
    with _WIKI_LOCK:
        now = time.monotonic()
        wait = _WIKI_SLOT["at"] - now
        if wait > 0:
            time.sleep(wait)
        _WIKI_SLOT["at"] = time.monotonic() + _WIKI_RATE["interval"]


def _wiki_backoff_for_429() -> None:
    """A429 means the whole lane is asking too fast, not this one request.

    Run49147914442 lost three long-form scenes to wikimedia:http429 while the
    one-per-second slot was still "honoured": concurrent workers each waited
    a second and then collided anyway. Doubling the shared interval (capped)
    slows every later search AND thumb in this process, which is what the
    server actually asked for; the retry below then spends that courtesy.
    """
    _WIKI_RATE["interval"] = min(6.0, max(_WIKI_RATE["interval"], _WIKI_MIN_INTERVAL) * 2.0)


def _open_with_429_retry(req: Any, timeout: float) -> Any:
    """One polite retry after a429, at the now-slower lane interval."""
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code != 429:
            raise
        # A throttled thumb stays visible in the run annotation even when the
        # retry recovers it: the reason list is how the next diagnosis starts.
        # (Search429s are noted by the caller only when they stay failed, so
        # one request never counts twice.)
        if "api.php" not in str(getattr(req, "full_url", "") or ""):
            _note_fetch_failure("wikimedia:thumb_http429")
        _wiki_backoff_for_429()
        _wait_for_wikimedia_slot()
        return urllib.request.urlopen(req, timeout=timeout)


def _fetch_wikimedia_image(
    query: str, timeout: float = 15.0, variant: int = 0,
) -> bytes | None:
    """Fetch an editorial photograph for `query`.

    `variant` chooses among the returned candidates. Search results are ordered
    and stable, so asking the same phrase five times yields the same top hit five
    times -- which is a slideshow even though every fetch succeeded. Rotating by
    the scene index is what makes consecutive scenes differ.
    """
    # filemime: photos only. The file-namespace search matches description
    # text, so a prose phrase happily returns svg/gif/webm/pdf documents and
    # the mime filter rejects every one of them -- `wikimedia:no_usable_candidate`
    # stayed the dominant failure even at gsrlimit25 (9 hits, run49104622706).
    #
    # Two bounded search attempts: the exact phrase first (precision), then an
    # OR join of its words (recall). Commons ANDs every term, and the noir
    # backdrops are dense with rare words ("flickering streetlight"), so
    # run49128396784 got zero pages on all14 attempts (wikimedia:empty_results)
    # and7/8 scenes fell to the synthetic plate the media QC refused as
    # single_picture_video. CirrusSearch ORs inside parens while filemime still
    # binds the whole expression to photos, so any subject match answers.
    words = [w for w in re.split(r"[^A-Za-z0-9'-]+", query.strip()) if w][:6]
    attempts = [query.strip()[:100]]
    if len(words) > 2:
        attempts.append("(" + " OR ".join(words) + ")")
    # gsrlimit25 not5: when a phrase does match documents, more candidates
    # still leave the filter something to accept and keep variant rotation
    # meaningful.
    # Wikimedia rate-limits concurrent bursts hard (http429 appeared even with
    # the batch already reduced to two workers, and again on thumb fetches
    # after the search itself was throttled). Every request to commons -- search
    # or thumb -- takes the one-per-second slot.
    ordered: list = []
    attempt_used = -1
    try:
        for attempt_idx, attempt in enumerate(attempts):
            raw_search = f"{attempt} filemime:image/jpeg"
            q = urllib.parse.quote(raw_search, safe="")
            url = (
                f"https://commons.wikimedia.org/w/api.php?action=query&generator=search"
                f"&gsrnamespace=6&gsrsearch={q}&gsrlimit=25&prop=imageinfo&iiprop=url|mime"
                f"&iiurlwidth=1280&format=json"
            )
            _wait_for_wikimedia_slot()
            req = urllib.request.Request(url, headers={"User-Agent": "KhattriEmpireStudio/1.0"})
            with _open_with_429_retry(req, timeout) as resp:
                doc = json.loads(resp.read().decode("utf-8"))
            pages = ((doc.get("query") or {}).get("pages")) or {}
            ordered = list(pages.values())
            if ordered:
                attempt_used = attempt_idx
                break
        if not ordered:
            _note_fetch_failure("wikimedia:empty_results")
            return None
        if variant:
            shift = variant % len(ordered)
            ordered = ordered[shift:] + ordered[:shift]
        # Subject gate on the OR-join fallback only: the exact-phrase attempt
        # already AND-matched every term, while the OR recall path ("any of
        # six words") is how a headline about AI models pulled street-style
        # fashion photographs (observed 2026-12-14, CH3 edition22 strip).
        # Two-word rungs/backdrops never gate -- see the helper (three
        # content words are enough to judge, generics excluded).
        subject_rejects = 0
        for page in ordered:
            if attempt_used == 1 and _editorial_subject_reject(
                str(page.get("title") or ""), query
            ):
                subject_rejects += 1
                continue
            infos = page.get("imageinfo") or []
            for info in infos:
                mime = str(info.get("mime") or "").lower()
                if mime not in ("image/jpeg", "image/png", "image/webp"):
                    continue
                thumb = str(info.get("thumburl") or info.get("url") or "")
                if not thumb.startswith("https://"):
                    continue
                _wait_for_wikimedia_slot()
                try:
                    r2 = urllib.request.Request(thumb, headers={"User-Agent": "KhattriEmpireStudio/1.0"})
                    with _open_with_429_retry(r2, timeout) as ir:
                        data = ir.read(16_000_000)
                        if len(data) > 12_000:
                            return data
                except urllib.error.HTTPError as thumb_exc:
                    # One throttled thumb must not abort the other24
                    # candidates -- that was turning a single429 into a
                    # whole-scene fallback.
                    _note_fetch_failure(f"wikimedia:thumb_http{thumb_exc.code}")
                    continue
                except Exception as thumb_exc:
                    _note_fetch_failure(f"wikimedia:thumb_{type(thumb_exc).__name__}")
                    continue
        if subject_rejects:
            _note_fetch_failure(f"wikimedia:all_rejected_no_subject_match {subject_rejects}")
        else:
            _note_fetch_failure("wikimedia:no_usable_candidate")
        return None
    except urllib.error.HTTPError as exc:
        _note_fetch_failure(f"wikimedia:http{exc.code}")
        return None
    except Exception as exc:
        _note_fetch_failure(f"wikimedia:{type(exc).__name__}")
        return None
    return None


# Words that carry no search value: they describe the *treatment* the renderer
# applies (cinematography, lighting, grading) rather than the subject. Wikimedia
# matches on subjects, so these actively hurt the query.
_STYLE_WORDS = frozenset({
    "cinematic", "cinematography", "chiaroscuro", "noir", "moody", "dramatic",
    "atmospheric", "shallow", "depth", "field", "color", "colour", "grading",
    "film", "still", "35mm", "grain", "high-end", "thriller", "photography",
    "psychology", "psychological", "tension", "metaphor", "dark", "subtle",
    "sharp", "soft", "lighting", "lit", "rim", "isolated", "minimalist",
})


def _backdrop_phrase(prompt: str, max_words: int = 7) -> str:
    """The first clause of a styled art prompt, style words stripped.

    Backdrops are written as photo subjects ("lone silhouette standing under
    flickering streetlight raining alley"), which is what an editorial file
    search can actually match -- unlike the topic prose in the second clause.
    """
    clauses = [c for c in prompt.split(",") if c and c.strip()]
    if not clauses:
        return ""
    words = [w for w in re.split(r"[^A-Za-z0-9'-]+", clauses[0]) if w]
    return " ".join([w for w in words if w.lower() not in _STYLE_WORDS][:max_words]).strip()


def _search_phrase_from_prompt(
    prompt: str, *, max_words: int = 7, variant: int = 0,
) -> str:
    """A plain subject phrase for an image search, from a styled art prompt.

    "lone silhouette standing under flickering streetlight in dark rainy alley,
    moody noir cinematography, chiaroscuro shadows" becomes
    "lone silhouette standing under flickering streetlight raining alley".

    Two things here are load-bearing and were both wrong before.

    FIRST: the clause taken must be the one that varies. The CH1 renderer builds
    each scene as `"{backdrop}, dark psychology visual metaphor for: {topic}"`,
    so the FIRST clause is the backdrop -- one of eight fixed strings -- and the
    topic lives in the second. Taking clause 0 meant every scene in a video
    searched for the same backdrop, returned the same photograph, and the render
    encoded that one picture for its whole runtime. Measured: five scenes, five
    successful fetches, one distinct image hash. That is the slideshow.

    SECOND: search results are ordered, so the same phrase always returns the
    same top hit. `variant` (the scene index) rotates which acceptable result is
    taken, so consecutive scenes built on the same backdrop still get different
    photographs instead of the first one five times.

    When a prompt has no varying clause at all, the whole prompt is used rather
    than silently colliding.
    """
    if not prompt:
        return ""
    clauses = [c for c in prompt.split(",") if c and c.strip()]

    def _subject(clause: str) -> list[str]:
        words = [w for w in re.split(r"[^A-Za-z0-9'-]+", clause) if w]
        return [w for w in words if w.lower() not in _STYLE_WORDS]

    # Prefer a clause that explicitly introduces the varying subject. The CH1
    # renderer marks it as "... visual metaphor for: {topic}"; that marker is a
    # far better signal than clause position or length, and clause position was
    # exactly what broke this.
    for clause in clauses:
        lowered = clause.lower()
        if "for:" in lowered:
            tail = clause.split("for:", 1)[1]
            subject = _subject(tail)
            if subject:
                return " ".join(subject[:max_words]).strip()

    # No marker: take the first clause with enough subject words to search on.
    for clause in clauses:
        subject = _subject(clause)
        if len(subject) >= 3:
            return " ".join(subject[:max_words]).strip()

    # Last resort: the whole prompt, styled words removed.
    words = _subject(prompt)
    return " ".join((words or prompt.split())[:max_words]).strip()


def _cached_image_is_usable(path: Path) -> bool:
    """Is a cached frame worth reusing, or should it be fetched again?

    Same two questions `_validate_and_fit_image` asks of a fresh download, asked
    of the cache: does it decode to a real size, and does it have enough
    luminance spread to be a photograph rather than a flat plate? Keeping the
    rules identical means the cache cannot hold something a download would have
    been rejected for.
    """
    import io

    from PIL import Image, ImageStat

    try:
        raw = Path(path).read_bytes()
        with Image.open(io.BytesIO(raw)) as img:
            rgb = img.convert("RGB")
            if min(rgb.size) < 320:
                return False
            return float(ImageStat.Stat(rgb.convert("L")).stddev[0]) >= 12.0
    except Exception:
        return False


def _lead_image_host_allowed(url: str) -> bool:
    """Rights gate for a story's own lead image (og:image).

    Only NASA properties qualify: US-government works are public domain,
    the same rights class as the image-API leg this sits beside. Every
    other host (press sites, blogs) is refused here even if a draft
    carries a URL -- an og:image from a news site is copyrighted content
    the pipeline must not lift.
    """
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return False
    if not host:
        return False
    return host == "nasa.gov" or host.endswith(".nasa.gov")


def _fetch_direct_image(url: str, timeout: float = 15.0) -> bytes | None:
    """Download one image URL (bounded); None on any failure."""
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "DeepTraceResearchDesk/1.0 (+https://github.com/1-Roof/KHATTRI-EMPIRE-ONE-ROOF)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(20_000_000)
        return data if data else None
    except Exception:  # noqa: BLE001 - the fallback legs are the recovery
        return None


def fetch_video_broll(
    query: str,
    out_path: Path,
    *,
    timeout: int = 90,
    max_bytes: int = 60_000_000,
) -> dict[str, Any] | None:
    """Download one short CC-licensed b-roll clip for a space story.

    Owner 2026-12-15: zoom/pan on stills is not scene movement; real
    video capability was probed live (run49596733286: archive.org
    streamed real mp4 bytes, usable=True) and this is the connection
    step. Rights: the archive.org search itself filters
    ``licenseurl:*creativecommons.org*`` (CC-licensed only), the same
    subject gate as the NASA image leg decides eligibility, and the
    download must pass the mp4 magic-byte check before it is trusted.
    Returns None on any miss -- the still legs remain the fallback.
    """
    q = (query or "").strip()
    if not q or not _query_suits_nasa(q):
        # Anime/non-space stories have no free, rights-clear video corpus
        # we trust; the still legs cover them honestly.
        return None
    tokens = [w for w in re.findall(r"[a-z]{4,}", q.casefold()) if w not in _GENERIC_SUBJECT_TERMS]
    terms = [w for w in tokens if w in _NASA_SPACE_TERMS][:6]
    if not terms:
        terms = ["space", "sun", "earth"]
    title_clause = "(" + " OR ".join(terms) + ")"
    search = (
        "https://archive.org/advancedsearch.php?q="
        + urllib.parse.quote(
            f"mediatype:(movies) AND licenseurl:(*creativecommons.org*) AND title:{title_clause}",
            safe="()*:.",
        )
        + "&fl[]=identifier&rows=5&page=1&output=json"
    )
    try:
        req = urllib.request.Request(
            search,
            headers={"User-Agent": "DeepTraceResearchDesk/1.0 (+https://github.com/1-Roof/KHATTRI-EMPIRE-ONE-ROOF)"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            docs = (json.loads(resp.read(1_000_000).decode("utf-8", "replace")).get("response") or {}).get("docs") or []
    except Exception:  # noqa: BLE001
        _note_fetch_failure("video:search_failed")
        return None
    if not docs:
        _note_fetch_failure("video:no_candidates")
        return None
    for doc in docs[:3]:
        ident = str(doc.get("identifier") or "")
        if not ident:
            continue
        try:
            mreq = urllib.request.Request(
                f"https://archive.org/metadata/{ident}",
                headers={"User-Agent": "DeepTraceResearchDesk/1.0 (+https://github.com/1-Roof/KHATTRI-EMPIRE-ONE-ROOF)"},
            )
            with urllib.request.urlopen(mreq, timeout=20) as resp:
                meta = json.loads(resp.read(2_000_000).decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            continue
        # Rights basis = the search's own licenseurl index filter (runs
        # 49615798006/49617962959: archive's METADATA endpoint returns
        # EMPTY licenseurl/rights/license even for items the CC-filtered
        # search matched -- the index has the field, the endpoint omits
        # it). Re-read the metadata only as a CONTRADICTION check: fields
        # present and none saying CC/PD -> reject (fail-closed on
        # conflicting evidence); fields empty -> the search filter is the
        # authority, proceed. Text and URL spellings both recognized.
        lic = " ".join(
            str(meta.get(k) or "") for k in ("licenseurl", "rights", "license")
        ).strip()
        if lic:
            lic_norm = re.sub(r"[\s\-_]+", "", lic.casefold())
            if "creativecommons" not in lic_norm and "publicdomain" not in lic_norm and "cc0" not in lic_norm:
                _note_fetch_failure("video:license_rejected:" + re.sub(r"[^a-z0-9.:/ ]", "", lic.casefold())[:70])
                continue
        files = meta.get("files") or []
        mp4s = [
            f for f in files
            if isinstance(f, dict)
            and str(f.get("name", "")).lower().endswith((".mp4", ".mpeg4"))
            and str(f.get("format", "")).lower() not in ("thumbnail", "poster")
        ]
        if not mp4s:
            continue

        def _size_of(f: dict[str, Any]) -> int:
            try:
                return int(f.get("size") or 0)
            except (TypeError, ValueError):
                return 0

        mp4s.sort(key=_size_of)
        for f in mp4s[:2]:
            if _size_of(f) > max_bytes:
                continue
            url = f"https://archive.org/download/{ident}/{urllib.parse.quote(str(f['name']))}"
            try:
                dreq = urllib.request.Request(
                    url,
                    headers={"User-Agent": "DeepTraceResearchDesk/1.0 (+https://github.com/1-Roof/KHATTRI-EMPIRE-ONE-ROOF)"},
                )
                with urllib.request.urlopen(dreq, timeout=timeout) as resp:
                    data = resp.read(max_bytes + 1)
            except Exception:  # noqa: BLE001
                _note_fetch_failure("video:download_failed")
                continue
            if len(data) < 100_000 or data[4:8] != b"ftyp":
                # not a real mp4 (magic bytes) or a stub -- never trusted
                _note_fetch_failure("video:not_mp4")
                continue
            out_path = Path(out_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(data)
            return {"ok": True, "path": str(out_path), "identifier": ident, "bytes": len(data)}
    return None


def fetch_cinematic_visual(
    prompt: str,
    out_path: Path,
    *,
    width: int = 1080,
    height: int = 1920,
    seed: int = 1,
    editorial_query: str | None = None,
    allow_wikimedia: bool = False,
    lead_image_url: str | None = None,
    visual_style: str | None = None,
    ai_only: bool = False,
) -> dict[str, Any]:
    """Fetch & cache a crisp real AI or editorial photograph at out_path.

    visual_style only shapes the AI-generation leg's prompt tail
    ("anime_inspired" vs the default "photoreal"); the editorial legs
    (NASA/Openverse) still return real photographs either way,
    so a style miss degrades to a topic-matched photo, never a mismatch.

    ai_only = the caller already chose an AI-styled beat: after the
    generation rounds miss, return honestly instead of substituting a
    photograph that contradicts the style (the caller's own plate is
    the fallback for that beat).
    """
    # OWNER BAN (2026-12-17, all five content platforms): Wikimedia is
    # banned including fallback, backup and source paths ("wikimedia chiii
    # ... channel kharab karega", "wikimedia nhi", and the all-platform
    # correction). The parameter survives so callers can prove they are
    # ban-aware, but True is fail-closed: no code path may reach
    # _fetch_wikimedia_image, and the default is the ban.
    if allow_wikimedia:
        return {"ok": False, "reason": "wikimedia_banned_all_platforms"}
    out_path = Path(out_path)
    # The disk cache used to short-circuit on file size alone. That is how a bad
    # image becomes permanent: any cached plate above 10 KB was served forever,
    # so a scene that fell back once kept its synthetic plate even after the
    # fetch path was fixed. Worse, size says nothing about whether the picture
    # is usable -- the procedural fallbacks are all comfortably over the limit.
    #
    # A cached frame is now re-checked for the same two properties the download
    # validator enforces: real dimensions and real luminance spread. A flat or
    # tiny cached image is discarded and re-fetched instead of being trusted.
    if out_path.is_file() and out_path.stat().st_size > 10_000:
        if _cached_image_is_usable(out_path):
            return {"ok": True, "path": str(out_path), "source": "cached_disk"}
        try:
            out_path.unlink()
        except OSError:
            pass

    # Story lead image (og:image): when the feed hands over the story's
    # OWN picture and the host is a NASA property (public domain, same
    # rights class as the image-API leg), it is the most topic-matched
    # photograph that exists -- it IS the story's picture. Run49569766070
    # showed the gap: a solar-filaments APOD story rendered with press
    # photos instead of the APOD image itself. Domain-gated above, same
    # download validator as every other leg, and a failed lead simply
    # continues into the normal legs (never a hard dependency).
    lead = (lead_image_url or "").strip()
    if lead and _lead_image_host_allowed(lead):
        raw_lead = _fetch_direct_image(lead)
        if raw_lead and _validate_and_fit_image(raw_lead, out_path, width, height):
            return {"ok": True, "path": str(out_path), "source": "story_lead_image"}
        _note_fetch_failure("lead:validate_rejected" if raw_lead else "lead:fetch_failed")

    seed_int = seed if seed > 0 else int(hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:8], 16)

    # Two bounded rounds before accepting remote failure. Providers answer the
    # health probe and still refuse the real burst (the batch fetches run
    # four-wide, which is exactly what rate limiters punish), and a transient
    # miss used to go straight to the caller's procedural fallback -- which the
    # variety gate then refuses as `synthetic_scenes_present`, so a two-second
    # hiccup cost the whole publish (observed 2026-12-13:6/8 scenes on the
    # long fell back and all three videos were held). Round two re-asks with a
    # different seed/variant so a rejected or rate-limited answer is not
    # simply requested again the same way.
    query = (editorial_query or "").strip()
    wiki_variant = (seed_int if seed <= 0 else seed)
    for round_idx in range(2):
        if round_idx:
            #5s before round two: Wikimedia's429s clear in seconds and the
            # first round just spent its own requests.
            time.sleep(2.0 + 3.0 * round_idx)

        # 1. Pollinations Flux AI scene matching the exact shot prompt
        raw = _fetch_pollinations_image(
            prompt,
            width=width,
            height=height,
            seed=seed_int + round_idx * 7919,
            visual_style=visual_style or "photoreal",
        )
        if raw and _validate_and_fit_image(raw, out_path, width, height):
            return {"ok": True, "path": str(out_path), "source": "pollinations_flux"}

        if ai_only:
            # Anime-styled beat: generation missed (pollinations down or
            # paywalled) -- a real photograph would break the style the
            # owner asked for on this shot; the caller draws its own
            # anime-inspired plate instead.
            _note_fetch_failure("style:ai_leg_unavailable")
            return {"ok": False, "reason": "ai_only_generation_unavailable"}

        # 2. Editorial photograph fallbacks.
        #
        # These used to run ONLY when the caller passed an explicit editorial_query,
        # and the CH1 renderer never does -- its specs carry a prompt and a seed,
        # nothing else. So when Pollinations was unreachable every single scene fell
        # through to the caller's procedural fallback. That fallback drew one dark
        # gradient with a jittered spotlight: five scenes hashed as five distinct
        # images while differing by at most 10.17 on an 8x8 luma comparison, i.e.
        # the viewer saw one picture and the evidence said five.
        #
        # A real photograph is always better than a synthetic plate, so when no
        # editorial_query was supplied these now derive a search phrase from the
        # prompt itself. NASA stays gated behind editorial_query because its corpus
        # is space and earth science and would return nonsense for a noir prompt;
        # AND a non-space editorial headline must not pull a fuzzy space hit
        # either (subject allowlist, see _query_suits_nasa).
        # Wikimedia searches anything, so it gets a chance on every scene.
        if query and _query_suits_nasa(query):
            raw_nasa = _fetch_nasa_image(query, variant=wiki_variant + round_idx)
            if raw_nasa:
                if _validate_and_fit_image(raw_nasa, out_path, width, height):
                    return {"ok": True, "path": str(out_path), "source": "nasa_images"}
                _note_fetch_failure("nasa:validate_rejected")

        derived = query or _search_phrase_from_prompt(prompt, variant=seed + round_idx)
        if not query:
            # The editorial leg searches the BACKDROP clause in BOTH rounds,
            # never the topic prose. The topic clause varies per scene, which
            # is why it used to be preferred, but it is prose ("The door opens
            # slowly and the visitor") and Commons full-text search matches
            # ANY file whose description mentions those words -- so once
            # Pollinations was paywalled (http402) that leg stopped coming
            # back empty and started shipping loosely-related JPEGs:
            # sfgfzPJPLJ0 published2026-12-13 with8/8 topic-clause matches,
            # premium scored the run100/100, and the owner called the video
            # garbage. The backdrop IS a photo subject (the workflow probe,
            # which searches backdrop phrasing, fetched and validated a real
            # photograph on the same run), it rotates per scene
            # (CH1_NOIR_BACKDROPS[idx % 8]), and the scene-seeded variant
            # keeps consecutive fetches on different candidates, so the
            # anti-slideshow protections hold without the prose search.
            backdrop = _backdrop_phrase(prompt)
            if backdrop:
                derived = backdrop
        if derived:
            # 3. Openverse: free CC0/public-domain photographs, no key and no
            #    attribution burden. This is the real-photo leg for callers
            #    that banned Wikimedia (CH1, owner verdict 2026-12-13) and for
            #    any run where Commons is rate-limiting -- same subject phrase,
            #    same download validator as every other leg.
            raw_ov = _fetch_openverse_image(derived, variant=wiki_variant + round_idx)
            if raw_ov and _validate_and_fit_image(raw_ov, out_path, width, height):
                return {"ok": True, "path": str(out_path), "source": "openverse_cc0"}

        if derived and allow_wikimedia:
            # 4. Wikimedia stays last for the channels that still allow it;
            #    CH1 passes allow_wikimedia=False and never reaches this leg.
            raw_wiki = _fetch_wikimedia_image(derived, variant=wiki_variant + round_idx)
            if raw_wiki and _validate_and_fit_image(raw_wiki, out_path, width, height):
                return {"ok": True, "path": str(out_path), "source": "wikimedia_commons"}

    # NOTE: no backdrop second-chance for editorial callers here. It was
    # added and reverted the same day (owner directive: "random ya unrelated
    # visuals avoid karo"): run49541864808 on an anime-cast headline fetched
    # a bedroom twice and a rose -- photos that pass a subject check against
    # their own generic backdrop phrase but match the STORY not at all. The
    # neutral procedural plate is the honest fallback for a topic CC0 photo
    # corpora cannot serve; CH1's no-editorial path keeps its theme-matched
    # noir backdrops as before.
    return {"ok": False, "reason": "remote_visual_unavailable"}


def fetch_cinematic_visuals_batch(
    specs: list[dict[str, Any]],
    *,
    width: int = 1080,
    height: int = 1920,
    max_workers: int = 4,
    allow_wikimedia: bool = False,
) -> list[dict[str, Any]]:
    """Fetch multiple shot/scene visuals concurrently while preserving input order."""
    from concurrent.futures import ThreadPoolExecutor

    if not specs:
        return []

    def _one(spec: dict[str, Any]) -> dict[str, Any]:
        return fetch_cinematic_visual(
            str(spec.get("prompt") or ""),
            Path(spec["out_path"]),
            width=width,
            height=height,
            seed=int(spec.get("seed") or 1),
            editorial_query=spec.get("editorial_query"),
            allow_wikimedia=allow_wikimedia,
            lead_image_url=spec.get("lead_image_url"),
            visual_style=spec.get("visual_style"),
            ai_only=bool(spec.get("visual_style") == "anime_inspired"),
        )

    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(specs)))) as pool:
        return list(pool.map(_one, specs))


_SCRIM_CACHE: dict[tuple[int, int, float, float], Any] = {}


def _get_scrim_overlay(width: int, height: int, darken_top: float, darken_bottom: float):
    from PIL import Image, ImageDraw

    key = (width, height, round(float(darken_top), 3), round(float(darken_bottom), 3))
    cached = _SCRIM_CACHE.get(key)
    if cached is not None:
        return cached
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    top_h = int(height * 0.28)
    for step in range(24):
        u = 1.0 - (step / 23.0)
        a = int(255 * darken_top * (u ** 1.4))
        y_a = int(step * top_h / 24)
        y_b = int((step + 1) * top_h / 24) + 1
        odraw.rectangle((0, y_a, width, y_b), fill=(6, 8, 14, a))

    bot_start = int(height * 0.54)
    bot_h = height - bot_start
    for step in range(28):
        u = step / 27.0
        a = int(255 * darken_bottom * (u ** 1.25))
        y_a = bot_start + int(step * bot_h / 28)
        y_b = bot_start + int((step + 1) * bot_h / 28) + 1
        odraw.rectangle((0, y_a, width, y_b), fill=(6, 8, 14, a))

    _SCRIM_CACHE[key] = overlay
    return overlay


def render_ken_burns_frame(
    img: Any,
    *,
    width: int,
    height: int,
    progress: float,
    shot_index: int,
    darken_top: float = 0.35,
    darken_bottom: float = 0.62,
):
    """Apply smooth 24fps sub-pixel zoom/pan + cached cinema gradient scrims."""
    from PIL import Image

    t = max(0.0, min(1.0, float(progress)))
    ease = 0.5 - 0.5 * math.cos(math.pi * t)
    # Travel is what the media QC actually measures. It samples two frames 0.45s
    # apart and demands a mean luma delta of 0.75, but a whole scene spans one
    # Ken Burns ramp, so 0.45s of a 1.02->1.13 push is only ~0.1% of the frame --
    # measured 0.639 against a 0.75 floor, and every CH1 short was refused as
    # "low_motion_variance" (run 48593097043). The floor is correct: a channel
    # whose shots do not move is a slideshow. The motion was simply too small to
    # exist at 0.45s. 1.06->1.24 keeps the same easing and direction alternation
    # and puts real travel into every sampled window without turning the shot
    # into a crash zoom. Reverted by restoring the 0.11 span and 1.02/1.13 bases.
    zoom = (1.06 + 0.18 * ease) if (shot_index % 2 == 0) else (1.24 - 0.18 * ease)

    iw, ih = img.size
    crop_w = max(16.0, iw / zoom)
    crop_h = max(16.0, ih / zoom)
    max_dx = max(0.0, iw - crop_w)
    max_dy = max(0.0, ih - crop_h)
    pan_dir = 1.0 if (shot_index % 3 != 1) else -1.0
    pan_u = ease if pan_dir > 0 else (1.0 - ease)
    x0 = max_dx * (0.2 + 0.6 * pan_u)
    y0 = max_dy * (0.35 + 0.3 * (1.0 - ease))
    frame = img.transform(
        (width, height),
        Image.Transform.EXTENT,
        data=(x0, y0, x0 + crop_w, y0 + crop_h),
        resample=Image.Resampling.BILINEAR if min(width, height) >= 900 else Image.Resampling.BICUBIC,
    )

    overlay = _get_scrim_overlay(width, height, darken_top, darken_bottom)
    frame_rgba = frame.convert("RGBA")
    frame_rgba.alpha_composite(overlay)
    return frame_rgba


def build_word_timed_captions(
    text: str,
    start_s: float,
    end_s: float,
    *,
    words_per_cue: int = 4,
) -> list[dict[str, Any]]:
    """Split text on natural clause boundaries into 3–4 word viral cues synced by speaking weight."""
    cleaned = clean_display_text(text)
    words = [w for w in cleaned.split() if w]
    if not words:
        return []

    dur = max(0.4, float(end_s) - float(start_s))

    def _weight(word: str) -> float:
        base = max(2.2, len(re.sub(r"[^A-Za-z0-9]", "", word)))
        if word.endswith((".", "!", "?")):
            base += 4.0
        elif word.endswith((",", ";", ":")):
            base += 2.2
        return base

    weights = [_weight(w) for w in words]
    total_w = max(sum(weights), 1.0)

    word_spans: list[dict[str, Any]] = []
    cursor = float(start_s)
    for w, wt in zip(words, weights):
        wd = dur * (wt / total_w)
        word_spans.append({"word": w, "start": cursor, "end": cursor + wd})
        cursor += wd
    if word_spans:
        word_spans[-1]["end"] = float(end_s)

    # Group into 3-4 word cues, breaking early at punctuation for clean phrasing
    cues: list[dict[str, Any]] = []
    cur: list[dict[str, Any]] = []
    for ws in word_spans:
        cur.append(ws)
        end_punct = ws["word"].endswith((".", "!", "?", ",", ";", ":"))
        if len(cur) >= words_per_cue or (end_punct and len(cur) >= 2):
            cues.append(
                {
                    "start": cur[0]["start"],
                    "end": cur[-1]["end"],
                    "words": cur,
                    "text": " ".join(x["word"] for x in cur),
                }
            )
            cur = []
    if cur:
        cues.append(
            {
                "start": cur[0]["start"],
                "end": cur[-1]["end"],
                "words": cur,
                "text": " ".join(x["word"] for x in cur),
            }
        )
    return cues


def draw_viral_captions(
    draw: Any,
    cues: list[dict[str, Any]],
    t: float,
    *,
    width: int,
    y_center: int,
    font: Any,
    highlight_rgb: tuple[int, int, int] = (255, 204, 64),
    base_rgb: tuple[int, int, int] = (255, 255, 255),
    max_width: int | None = None,
) -> None:
    """Draw bold, centered 3–4 word viral captions with active-word color pop (no ugly grey box)."""
    active_cue = None
    for cue in cues:
        if cue["start"] <= t <= cue["end"] + 0.04:
            active_cue = cue
            break
    if active_cue is None and cues:
        if t < cues[0]["start"]:
            active_cue = cues[0]
        elif t >= cues[-1]["end"]:
            active_cue = cues[-1]
    if active_cue is None:
        return

    words = active_cue["words"]
    if not words:
        return

    limit_w = max_width or int(width * 0.86)
    try:
        space_w = int(draw.textlength(" ", font=font))
    except Exception:
        space_w = 12

    # Wrap into max 2 clean centered lines
    lines: list[list[dict[str, Any]]] = []
    cur_line: list[dict[str, Any]] = []
    cur_w = 0
    for ws in words:
        try:
            ww = int(draw.textlength(ws["word"], font=font))
        except Exception:
            ww = len(ws["word"]) * 24
        if cur_line and cur_w + space_w + ww > limit_w:
            lines.append(cur_line)
            cur_line = [ws]
            cur_w = ww
        else:
            cur_w = cur_w + (space_w if cur_line else 0) + ww
            cur_line.append(ws)
    if cur_line:
        lines.append(cur_line)

    font_sz = int(getattr(font, "size", 48) or 48)
    line_h = int(font_sz * 1.32)
    total_h = len(lines[:2]) * line_h
    y_start = int(y_center - total_h / 2)
    stroke_w = max(3, font_sz // 13)

    for l_idx, line_words in enumerate(lines[:2]):
        line_str = " ".join(x["word"] for x in line_words)
        try:
            lw = int(draw.textlength(line_str, font=font))
        except Exception:
            lw = len(line_str) * 24
        cx = max(20, (width - lw) // 2)
        ly = y_start + l_idx * line_h
        for ws in line_words:
            wtxt = ws["word"]
            is_active = ws["start"] <= t <= ws["end"] + 0.04
            col = (*highlight_rgb, 255) if is_active else (*base_rgb, 255)
            # Soft drop shadow + crisp dark outline for instant readability over any photo
            draw.text((cx + 3, ly + 4), wtxt, font=font, fill=(0, 0, 0, 215))
            draw.text(
                (cx, ly),
                wtxt,
                font=font,
                fill=col,
                stroke_width=stroke_w,
                stroke_fill=(8, 10, 16, 255),
            )
            try:
                cx += int(draw.textlength(wtxt + " ", font=font))
            except Exception:
                cx += (len(wtxt) + 1) * 24
