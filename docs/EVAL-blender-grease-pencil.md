# EVAL: Blender Grease Pencil — 2D-in-3D / frame-by-frame (Owner §8, 2026-12-19)

**Verdict: EVALUATED, DEPLOYABLE BUT NOT YET PRODUCTION-QUALITY — hold for
quality bar. Honest facts only (evidence in session runs).**

| Aspect | Measured / verified |
|---|---|
| Availability | ✅ `bpy 5.0.1` wheel (PyPI, free/GPL) — installs on Python 3.11 |
| License | ✅ GPL — free tool; NO paid tool/trial dependency (AE = paid = banned) |
| Headless run | ✅ works via `.xstubs` GL shims (328 symbols, versioned EGL/GLX) + Cycles CPU |
| Render time | ⚠️ ~22-25 min CPU for 66-72 frames @1080×1920 (bottleneck MEASURED; GPU/EEVEE unavailable headless) |
| Multiplane 2.5D | ✅ depth planes + perspective 50mm + DoF f/2.8 + eased smoothstep pan = real parallax from geometry |
| Frame-by-frame character animation | ⚠️ Grease Pencil strokes need GL draw path in this build (epoxy asserts headless) — boil lines work via per-frame jittered mesh ribbons; TRUE hand-drawn GP animation needs GPU/GL workstation |
| Quality bar | ❌ current output = "ghatiya" per owner (2026-12-19) — pipeline mechanics OK, ART/animation quality below the selected 2D-flat reference bar |
| Free compute assumption | ❌ never assumed: sandbox CPU only, no free GPU, no 24/7 claim |

**Decision (per owner):** outputs of the current pipeline are NOT publishable.
The engine/mechanics are preserved in `scripts/blender_gp_25d.py` for evaluation
continuation; **no long renders until a tiny proof (1-2 frames) passes the
owner style bar first** (mistake-ledger rule `proof-first-long-renders`).

**Next eval steps (auto):** character-expression frame-by-frame tests on the
2D-flat cel look (small proofs), GP on GL-capable runner if ever available,
render-time optimization (samples, resolution scale).
