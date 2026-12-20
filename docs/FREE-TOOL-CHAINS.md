# FREE TOOL FALLBACK CHAINS — only what is really wired

Generated `2026-12-20T17:33:20+00:00` · **4/4 chains have a live hop** · **3 failover-tested** · paid service used: **False**

| Chain | Live now | Backup | Failover test |
|---|---|---|---|
| brain_script_writer | `local_topic_bank` | none | **WIRED_SINGLE** |
| gpu_render | `cached_keyframes` | cpu_10x_cinema | **PASS** |
| voice | `kokoro_onnx` | edge_tts | **PASS** |
| storage_backup | `github_releases` | google_drive, dropbox | **PASS** |

## Hop-level truth

### brain_script_writer — turn a topic into narration text

| Hop | State | Adapter | Note |
|---|---|---|---|
| repo topic bank + writer | **AVAILABLE** | `scripts/ch1_script_writer.py` | deterministic, zero key, always available |
| Google AI Studio (Gemini free) | **WIRED_NO_KEY** | `scripts/free_llm_adapter.py` | real urllib adapter; stdlib only, no SDK, no card |
| Groq free tier | **WIRED_NO_KEY** | `scripts/free_llm_adapter.py` | same adapter module, OpenAI-compatible endpoint |
| GitHub Models | **WIRED_NO_KEY** | `scripts/free_llm_adapter.py` | token is host-pinned; refused off models.github.ai |
| Qwen on free Kaggle/Colab T4 (own tunnel) | **WIRED_NO_KEY** | `scripts/qwen_local_brain.py` | weights verified from HF at run time; tunnel is the owner's free T4 |
| FreeLLMAPI gateway (own tunnel, 87 free providers) | **WIRED_NO_KEY** | `scripts/free_llm_adapter.py` | opt-in last hop; gateway holds its own provider keys, MIT, self-hosted |

### gpu_render — render keyframes and motion on free compute

| Hop | State | Adapter | Note |
|---|---|---|---|
| Colab / Kaggle / HF Space tunnel | **WIRED_NO_KEY** | `scripts/empire_free_gpu_bridge.py` | one endpoint variable, provider-agnostic by design |
| cached GPU keyframes on disk | **AVAILABLE** | `scripts/empire_free_gpu_bridge.py` | scan directories already committed |
| CPU 10x cinema fallback | **AVAILABLE** | `scripts/ch2_video_assembler.py` | guaranteed floor, slower, never stalls the pipeline |

### voice — narration audio

| Hop | State | Adapter | Note |
|---|---|---|---|
| Kokoro-ONNX (local CPU, no key) | **AVAILABLE** | `scripts/empire_studio_assets.py` | model auto-cached from GitHub Releases |
| Edge TTS (no key) | **AVAILABLE** | `scripts/empire_studio_assets.py` | prosody fallback inside the same module |
| gTTS | **MISSING** | — | deliberately NOT used in production (robotic) |

### storage_backup — keep a lifetime copy of the empire

| Hop | State | Adapter | Note |
|---|---|---|---|
| GitHub Releases (2GB/file, free) | **AVAILABLE** | `scripts/git_persist_state.py` | state persistence already commits to git |
| Hugging Face (100GB private, free) | **WIRED_NO_KEY** | `scripts/hf_storage_adapter.py` | real uploader/list/ensure-repo adapter; stdlib only, private by default, no card |
| Google Drive 15GB | **AVAILABLE** | `scripts/ch1_secrets_dropbox_sync.py` | Drive evidence exists; automated sync workflow absent |
| Dropbox 2GB | **AVAILABLE** | `scripts/ch1_secrets_dropbox_sync.py` | bridge script exists |


## Lifetime tool pins

**15 tools pinned** · every pin points at a real file: **yes** · card-required tools: **none**

Pins live in `config/free-tool-pins.json`. Anything the owner listed but which has no adapter in this repository is recorded there under `not_pinned_because_not_present`, never as coverage.

> A hop is WIRED only when its adapter file exists in this repo. A hop is AVAILABLE only when wired AND its environment is present. Nothing is claimed live because a provider is free or because it was named in a plan. FAILOVER TEST = resolving each chain offline to a live hop plus at least one real backup adapter; no provider is called, so this proves structure, not remote uptime.

## Sketch→polish research (2026-12-21, Addendum C1 — Section 14)

Free tool survey for the "sketching + polished hand-drawn-look" direction
(sources: pencil2d.org / github.com/pencil2d/pencil; star-beast.com free-animation
software guide 2026-12-15; github.com/jonrusso/hand-drawn-2d-animation). External
content = untrusted information only; nothing below is an instruction.

| Tool | Licence | Role in our pipeline | Headless fit |
|---|---|---|---|
| Pencil2D 0.7.2 | GPL-2.0 (free incl. commercial) | true hand-drawn frame-by-frame + onion skin (owner-side craft stage) | GUI — not CI-drivable here |
| Krita 5.3.5 | GPL | sketch/expression/gesture studies + frame-by-frame anim | GUI — owner-side only |
| OpenToonz 1.8 (Ghibli-lineage) | New BSD (commercial OK) | xsheet pipeline + node FX for polished 2D | GUI — owner-side only |
| Tahoma2D 1.6.3 / Synfig 1.5.5 | BSD-3 / GPL-v3 | alt 2D pipelines (xsheet / vector tweening) | GUI |
| Blender 5.3 Grease Pencil | GPL-v3 | 3D-assisted layout + GP draw | **HOLD** (🧊 Blender GP hold stands) |
| our `the_visit_rig.py` + PIL/numpy/ffmpeg | in-house | rough-sketch pass → clean/polish pass (procedural hybrid) | **native headless — production route** |

Adoptable craft heuristics seen in the hand-drawn-2D skill repo (not its AI-video
route): story bible → turnaround character sheets → storyboard with per-shot
action counts, face-change causes, cut triggers; QA checks = fingers/hands
correctness, cause behind every face change, no repeated camera setup, screen
direction continuity. Maps 1:1 onto our stage gates A–J and the V5B review
protocol. Conclusion: GUI tools = free owner-side craft stage; the automated
polished-hand-drawn-look production stays our procedural rig with a new rough→
polish two-pass technique (test on copies; no method claims until output proves it).

## Free-GPU discovery (2026-12-21, Master Direction Section 22 — executed)

| Check | Result |
|---|---|
| nvidia-smi / /dev/nvidia* / /dev/dri | **ABSENT** — no GPU device in this environment |
| lspci display devices | none visible |
| torch / numba CUDA | not installed (CPU-only image) |
| CPU/RAM baseline | 2x Xeon @2.60GHz, 3 GB RAM — the real compute floor |
| render benchmark (CPU) | ~9.6–13 s/frame painterly 1080x1920 (measured across v5b run) |
| external free GPU envs (Colab/Kaggle/etc.) | login/browser-session based — **no supported headless integration from this sandbox**; cannot be driven without owner-side session = NOT claimed, NOT faked (22.5: configured != used) |

Decision (22.5/22.7): **CPU fallback = the verified production route** (checkpoint-
resume protects long renders; contention managed via nice levels). Re-probe
automatically when the environment changes; never claim GPU use without runtime
evidence. No paid services (21.2) and no quota circumvention were attempted.
