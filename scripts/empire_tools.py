#!/usr/bin/env python3
"""The empire's added tools: install the agent skills, and prove each tool by using it.

config/empire-tools.json holds every tool, its fixed version, its licence and what
was decided about it. A tool counts as working only after it did one small real job.

  python3 scripts/empire_tools.py --skills             install the skills for this checkout
  python3 scripts/empire_tools.py --prove manim        one real job, printed as JSON
  python3 scripts/empire_tools.py --collect DIR --write state/empire-tools-proof.json

Each proof installs only its own fixed version. empire-tools-proof.yml gives every
proof its own machine, so no tool can disturb the video setup or another tool.
"""
from __future__ import annotations

import argparse
import array
import asyncio
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "config" / "empire-tools.json"
SKILLS = ROOT / ".claude" / "skills"
# No usage data leaves for any tool that asks.
QUIET = {"DO_NOT_TRACK": "1", "HYPERFRAMES_NO_TELEMETRY": "1", "HYPERFRAMES_SKIP_SKILLS": "1",
         "DISABLE_TELEMETRY": "1", "SCARF_NO_ANALYTICS": "1", "HF_HUB_DISABLE_TELEMETRY": "1"}


def catalog() -> dict[str, dict]:
    return {tool["id"]: tool for tool in json.loads(CATALOG.read_text(encoding="utf-8"))["tools"]}


def run(*command: object, cwd: Path | None = None, timeout: int = 900, env: dict | None = None) -> str:
    done = subprocess.run([str(part) for part in command], cwd=cwd, timeout=timeout, check=False,
                          capture_output=True, text=True, env={**os.environ, **QUIET, **(env or {})})
    if done.returncode:
        said = (done.stderr + done.stdout).strip()
        raise RuntimeError(f"{Path(str(command[0])).name}: " + (said if len(said) < 600 else f"{said[:300]} ... {said[-300:]}"))
    return done.stdout


def pip(*packages: str) -> None:
    run(sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", *packages, timeout=1500)


def fetch(repo: str, commit: str, folder: Path) -> Path:
    folder.mkdir(parents=True)
    run("git", "init", "-q", cwd=folder)
    run("git", "fetch", "-q", "--depth", "1", f"https://github.com/{repo}.git", commit, cwd=folder)
    run("git", "checkout", "-q", "FETCH_HEAD", cwd=folder)
    return folder


def video(path: Path) -> dict:
    """What the file really holds, counted frame by frame, not what a tool claims."""
    info = json.loads(run("ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,nb_read_frames", "-of", "json", path))["streams"][0]
    hashes = run("ffmpeg", "-v", "error", "-i", path, "-map", "0:v:0", "-f", "framemd5", "-").splitlines()
    pictures = {line.rsplit(",", 1)[1].strip() for line in hashes if line and not line.startswith("#")}
    return {"size": f"{info['width']}x{info['height']}", "frames": int(info["nb_read_frames"]),
            "different_frames": len(pictures)}


def need(condition: object, what: str) -> None:
    if not condition:
        raise RuntimeError(what)


# ---- skills --------------------------------------------------------------------

def install_skills(target: Path) -> list[dict]:
    """One folder per skill. A repository with many skills gives only those the catalog names."""
    rows = []
    for tool in catalog().values():
        skill = tool.get("skill")
        if not skill:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            source = fetch(skill["repo"], tool["pin"], Path(tmp, "repo"))
            many = [*skill.get("only", []), *skill.get("shared", [])]
            folders = {name: source / skill["path"] / name for name in many} or {tool["id"]: source / skill["path"]}
            for name, folder in folders.items():
                shared = name in skill.get("shared", [])
                need(folder.is_dir() and (shared or (folder / "SKILL.md").is_file()), f"{name}: no SKILL.md at the fixed commit")
                files = sorted(p for p in folder.rglob("*") if p.is_file() and not p.is_symlink())
                digest = hashlib.sha256()
                for path in files:
                    digest.update(path.relative_to(folder).as_posix().encode() + b"\0" + path.read_bytes())
                place = target / name
                if place.exists():
                    shutil.rmtree(place)
                shutil.copytree(folder, place, symlinks=True)
                for licence in source.glob("LICEN*"):
                    shutil.copy(licence, place / licence.name)
                if not shared:
                    rows.append({"id": name, "files": len(files), "sha256": digest.hexdigest()})
    return rows


def prove_skills(work: Path) -> dict:
    rows = install_skills(work / "skills")
    for row in rows:
        head = (work / "skills" / row["id"] / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
        need("name:" in head and "description:" in head, f"{row['id']}: an agent could not find it")
    found = run(sys.executable, work / "skills/ui-ux-pro-max/scripts/search.py", "dark dashboard", "--domain", "color")
    need(len(found) > 200, "ui-ux-pro-max search gave nothing")
    return {"installed": rows, "ui_ux_search_characters": len(found)}


# ---- video and sound -----------------------------------------------------------

def prove_ffmpeg(work: Path) -> dict:
    run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=4", "-g", "30", work / "whole.mp4")
    # LosslessCut's job: take seconds 1 to 3 out without encoding again.
    run("ffmpeg", "-v", "error", "-ss", "1", "-i", work / "whole.mp4", "-t", "2", "-c", "copy", work / "cut.mp4")

    def packets(path: Path) -> list[str]:
        lines = run("ffmpeg", "-v", "error", "-i", path, "-c", "copy", "-f", "framemd5", "-").splitlines()
        return [line.rsplit(",", 1)[1].strip() for line in lines if line and not line.startswith("#")]
    whole, cut = packets(work / "whole.mp4"), packets(work / "cut.mp4")
    need(len(cut) >= 58 and set(cut[1:]) <= set(whole), "the cut was encoded again")
    return {**video(work / "cut.mp4"), "packets_unchanged": len(cut)}


def prove_moviepy(work: Path) -> dict:
    pip("moviepy==" + catalog()["moviepy"]["pin"])
    (work / "job.py").write_text(
        "import numpy as np\nfrom moviepy import VideoClip\n"
        "VideoClip(lambda t: np.full((180, 320, 3), int(t * 200), dtype='uint8'), duration=1)"
        ".write_videofile('out.mp4', fps=24, logger=None)\n", encoding="utf-8")
    run(sys.executable, "job.py", cwd=work)
    facts = video(work / "out.mp4")
    need(facts["frames"] == 24 and facts["different_frames"] > 20, f"wrong video {facts}")
    return facts


def prove_manim(work: Path) -> dict:
    pip("manim==" + catalog()["manim"]["pin"])
    (work / "job.py").write_text(
        "from manim import *\nclass Proof(Scene):\n    def construct(self):\n"
        "        ring = Circle(color=GOLD)\n        self.play(Create(ring))\n"
        "        self.play(Transform(ring, Square(color=BLUE)), run_time=1)\n", encoding="utf-8")
    run(sys.executable, "-m", "manim", "render", "-ql", "--disable_caching", "job.py", "Proof", cwd=work)
    facts = video(next((work / "media").rglob("Proof.mp4")))
    need(facts["frames"] >= 28 and facts["different_frames"] > 15, f"wrong video {facts}")
    return facts


def prove_hyperframes(work: Path) -> dict:
    tools = catalog()
    run("npm", "init", "-y", cwd=work)
    run("npm", "install", "--no-audit", "--no-fund", f"hyperframes@{tools['hyperframes']['pin']}",
        f"three@{tools['three']['pin']}", cwd=work)
    scene = work / "scene"
    scene.mkdir()
    for name in ("three.module.js", "three.core.js"):
        shutil.copy(work / "node_modules/three/build" / name, scene / name)
    (scene / "index.html").write_text("""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=640, height=360"><style>html,body{margin:0;background:#101018}</style></head>
<body><div id="root" data-composition-id="main" data-start="0" data-duration="2" data-width="640" data-height="360">
<canvas id="view" class="clip" data-start="0" data-duration="2" data-track-index="0" width="640" height="360"></canvas></div>
<script type="module">
import * as THREE from "./three.module.js";
const renderer = new THREE.WebGLRenderer({canvas: document.getElementById("view"), preserveDrawingBuffer: true});
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(50, 640 / 360, 0.1, 20);
camera.position.z = 4;
const cube = new THREE.Mesh(new THREE.BoxGeometry(1.6, 1.6, 1.6), new THREE.MeshStandardMaterial({color: 0xd4a017}));
const lamp = new THREE.DirectionalLight(0xffffff, 3);
lamp.position.set(2, 3, 4);
scene.add(cube, lamp, new THREE.AmbientLight(0x8080ff, 0.6));
const draw = (time) => { cube.rotation.set(time, time * 1.5, 0); renderer.render(scene, camera); };
window.addEventListener("hf-seek", (event) => draw(event.detail.time));
draw(0);
</script></body></html>
""", encoding="utf-8")
    run("npx", "hyperframes", "render", scene, "-o", work / "out.mp4", cwd=work, timeout=900)
    facts = video(work / "out.mp4")
    need(facts["frames"] >= 48 and facts["different_frames"] > 40, f"the 3D scene did not move: {facts}")
    return facts


MOTION_SCENE = '''\
// Rapier drops the ball, Theatre.js moves the camera, GSAP moves the title, React Three
// Fiber builds the scene, Three.js draws it, Postprocessing adds the glow, Tone.js the sound.
import * as THREE from "three";
import RAPIER from "@dimforge/rapier3d-compat";
import { getProject } from "@theatre/core";
import { BlendFunction, BloomEffect, EffectComposer, EffectPass, RenderPass } from "postprocessing";
import { createRoot, extend } from "@react-three/fiber";
import { createElement as h } from "react";
import gsap from "gsap";
import * as Tone from "tone";

extend(THREE);
const FPS = 24, WIDTH = 640, HEIGHT = 360;

// Theatre.js: a camera move saved as data, the way its editor exports it.
const key = (id, position, value) => ({ id, position, value, connectedRight: true, handles: [0.5, 1, 0.5, 0], type: "bezier" });
const cameraMove = {
  sheetsById: { Shot: {
    staticOverrides: { byObject: {} },
    sequence: { type: "PositionalSequence", length: 2, subUnitsPerUnit: 30, tracksByObject: { Camera: {
      trackIdByPropPath: { '["x"]': "track" },
      trackData: { track: { type: "BasicKeyframedTrack", __debugName: "x", keyframes: [key("a", 0, -3), key("b", 2, 3)] } },
    } } },
  } },
  definitionVersion: "0.4.0", revisionHistory: ["proof"],
};

function glow(canvas) {
  const picture = document.createElement("canvas");
  picture.width = WIDTH; picture.height = HEIGHT;
  const pen = picture.getContext("2d");
  pen.drawImage(canvas, 0, 0);
  const pixels = pen.getImageData(0, 0, WIDTH, HEIGHT).data;
  let light = 0;
  for (let i = 0; i < pixels.length; i += 4) light += pixels[i] + pixels[i + 1] + pixels[i + 2];
  return light / (WIDTH * HEIGHT * 3);
}

async function sound() {
  const buffer = await Tone.Offline(() => {
    const voice = new Tone.Synth().toDestination();
    ["C3", "E3", "G3", "C4"].forEach((note, step) => voice.triggerAttackRelease(note, 0.3, step * 0.5));
  }, 2, 1, 24000);
  const samples = buffer.getChannelData(0), bytes = new Uint8Array(samples.length * 2), view = new DataView(bytes.buffer);
  samples.forEach((value, i) => view.setInt16(i * 2, Math.max(-1, Math.min(1, value)) * 32767, true));
  let text = "";
  for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(text);
}

window.prepare = async () => {
  await RAPIER.init();
  const world = new RAPIER.World({ x: 0, y: -9.81, z: 0 });
  world.timestep = 1 / FPS;
  world.createCollider(RAPIER.ColliderDesc.cuboid(5, 0.1, 5).setRestitution(0.6));
  const body = world.createRigidBody(RAPIER.RigidBodyDesc.dynamic().setTranslation(0, 2.6, 0));
  world.createCollider(RAPIER.ColliderDesc.ball(0.5).setRestitution(0.6), body);

  const project = getProject("Empire", { state: cameraMove });
  await project.ready;
  const sheet = project.sheet("Shot"), camera = sheet.object("Camera", { x: 0 });
  camera.onValuesChange(() => {});  // keeps the value live while we step through time by hand

  const title = document.getElementById("title");
  const line = gsap.timeline({ paused: true }).to(title, { x: 300, duration: 2, ease: "power2.inOut" });

  const canvas = document.getElementById("view");
  const renderer = new THREE.WebGLRenderer({ canvas, preserveDrawingBuffer: true });
  const root = createRoot(canvas);
  await root.configure({ gl: renderer, frameloop: "never", size: { width: WIDTH, height: HEIGHT, top: 0, left: 0 }, dpr: 1 });
  const store = root.render(h("group", null,
    h("ambientLight", { intensity: 0.4 }),
    h("directionalLight", { position: [2, 4, 3], intensity: 2 }),
    h("mesh", { name: "ball" }, h("sphereGeometry", { args: [0.5, 32, 32] }),
      h("meshStandardMaterial", { color: "#d4a017", emissive: "#ff9a20", emissiveIntensity: 2 })),
    h("mesh", { name: "floor" }, h("boxGeometry", { args: [10, 0.2, 10] }), h("meshStandardMaterial", { color: "#303050" }))));
  for (let i = 0; i < 100 && !store.getState().scene.getObjectByName("ball"); i++) await new Promise((r) => setTimeout(r, 20));
  const { scene, camera: eye } = store.getState(), ball = scene.getObjectByName("ball");

  const composer = new EffectComposer(renderer, { frameBufferType: THREE.HalfFloatType });
  composer.setSize(WIDTH, HEIGHT);
  composer.addPass(new RenderPass(scene, eye));
  const bloom = new EffectPass(eye, new BloomEffect({ blendFunction: BlendFunction.ADD, intensity: 3, luminanceThreshold: 0.4, mipmapBlur: true }));
  composer.addPass(bloom);

  window.draw = (frame) => {
    if (frame) world.step();
    ball.position.y = body.translation().y;
    sheet.sequence.position = frame / FPS;
    eye.position.set(camera.value.x, 1.8, 5);
    eye.lookAt(0, 1, 0);
    eye.updateMatrixWorld();
    line.time(frame / FPS);
    composer.render(1 / FPS);
    return { ball: ball.position.y, camera: eye.position.x, title: gsap.getProperty(title, "x") };
  };
  window.draw(0);
  const withGlow = glow(canvas);
  renderer.setRenderTarget(null);
  renderer.render(scene, eye);
  return { objects: scene.children[0].children.length, light: { with_glow: withGlow, without: glow(canvas) }, sound: await sound() };
};
'''

MOTION_FILM = '''\
const fs = require("fs"), puppeteer = require("puppeteer-core");
(async () => {
  const browser = await puppeteer.launch({ executablePath: process.argv[2], headless: true,
    args: ["--no-sandbox", "--enable-unsafe-swiftshader", "--use-gl=angle", "--use-angle=swiftshader"] });
  const page = await browser.newPage(), path = [];
  await page.setViewport({ width: 640, height: 360 });
  await page.setContent('<style>body{margin:0}#title{position:absolute;left:20px;top:16px;color:#fff;font:700 28px sans-serif}</style>' +
    '<canvas id="view" width="640" height="360"></canvas><div id="title">EMPIRE</div>');
  await page.addScriptTag({ path: "scene.js" });
  const facts = await page.evaluate("window.prepare()");
  fs.writeFileSync("sound.raw", Buffer.from(facts.sound, "base64"));
  for (let frame = 0; frame < 48; frame++) {
    path.push(await page.evaluate(`window.draw(${frame})`));
    await page.screenshot({ path: `${String(frame).padStart(3, "0")}.png` });
  }
  await browser.close();
  console.log(JSON.stringify({ objects: facts.objects, light: facts.light, path }));
})().catch((error) => { console.error(error); process.exit(1); });
'''


def npm(work: Path, *packages: str) -> None:
    run("npm", "init", "-y", cwd=work)
    # No package may run its own code while it is being installed, and all versions are exact.
    run("npm", "install", "--no-audit", "--no-fund", "--ignore-scripts", "--save-exact", *packages, cwd=work)


def prove_motion(work: Path) -> dict:
    """One shot in which each of seven browser libraries has to do its own part."""
    pins = {name: catalog()[name]["pin"] for name in ("rapier", "theatre", "postprocessing", "tone", "gsap", "r3f")}
    npm(work, "three@0.187.0", f"@dimforge/rapier3d-compat@{pins['rapier']}", f"@theatre/core@{pins['theatre']}",
        f"postprocessing@{pins['postprocessing']}", f"tone@{pins['tone']}", f"gsap@{pins['gsap']}",
        f"@react-three/fiber@{pins['r3f']}", "react@19.3.1", "react-dom@19.3.1", "esbuild@0.28.2", "puppeteer-core@26.3.0")
    (work / "scene.mjs").write_text(MOTION_SCENE, encoding="utf-8")
    (work / "film.cjs").write_text(MOTION_FILM, encoding="utf-8")
    run("npx", "esbuild", "scene.mjs", "--bundle", "--format=iife", "--outfile=scene.js", "--log-level=error", cwd=work)
    chrome = os.environ.get("CHROME_BIN") or shutil.which("google-chrome") or shutil.which("chromium")
    need(chrome, "no Chrome on this machine")
    facts = json.loads(run("node", "film.cjs", chrome, cwd=work).strip().splitlines()[-1])
    path, light = facts["path"], facts["light"]
    fall = [step["ball"] for step in path]
    low = fall.index(min(fall))
    need(fall[0] > 2.5 and 0.4 < fall[low] < 0.7 and max(fall[low:]) > fall[low] + 0.2, "Rapier: the ball did not fall and bounce")
    need(path[0]["camera"] < -2.9 and path[-1]["camera"] > 2.9, "Theatre.js: the camera did not move")
    need(path[0]["title"] == 0 and path[-1]["title"] > 299, "GSAP: the title did not move")
    need(facts["objects"] == 4, "React Three Fiber: the scene is not complete")
    need(light["with_glow"] > light["without"] * 1.1, "Postprocessing: no glow")
    run("ffmpeg", "-v", "error", "-framerate", "24", "-i", "%03d.png", "-f", "s16le", "-ar", "24000", "-ac", "1",
        "-i", "sound.raw", "-pix_fmt", "yuv420p", "out.mp4", cwd=work)
    sound = array.array("h", (work / "sound.raw").read_bytes())
    need(len(sound) == 48000 and max(sound) > 3000, "Tone.js: no sound")
    made = video(work / "out.mp4")
    need(made["frames"] == 48 and made["different_frames"] > 40, f"the shot did not move: {made}")
    return {**made, "ball_from_to": [round(fall[0], 2), round(fall[low], 2)], "glow": round(light["with_glow"] / light["without"], 2),
            "camera_from_to": [round(path[0]["camera"], 2), round(path[-1]["camera"], 2)], "loudest_sample": max(sound)}


def prove_remotion(work: Path) -> dict:
    pin = catalog()["remotion"]["pin"]
    npm(work, f"remotion@{pin}", f"@remotion/cli@{pin}", "react@19.3.1", "react-dom@19.3.1")
    (work / "index.mjs").write_text("""import { createElement as h } from "react";
import { AbsoluteFill, Composition, interpolate, registerRoot, useCurrentFrame } from "remotion";
const Shot = () => h(AbsoluteFill, { style: { background: "#101018" } }, h("div", { style: { position: "absolute",
  width: 90, height: 90, background: "#d4a017", top: 135, left: interpolate(useCurrentFrame(), [0, 47], [20, 530]) } }));
registerRoot(() => h(Composition, { id: "Shot", component: Shot, durationInFrames: 48, fps: 24, width: 640, height: 360 }));
""", encoding="utf-8")
    chrome = os.environ.get("CHROME_BIN")
    run("npx", "remotion", "render", "index.mjs", "Shot", "out.mp4", "--log=error",
        *([f"--browser-executable={chrome}"] if chrome else []), cwd=work)
    facts = video(work / "out.mp4")
    need(facts["frames"] == 48 and facts["different_frames"] > 40, f"the square did not move: {facts}")
    return facts


def _speech(work: Path, text: str) -> Path:
    pip("edge-tts==7.4.2")
    run(sys.executable, "-m", "edge_tts", "--voice", "en-US-GuyNeural", "--text", text, "--write-media", work / "in.mp3")
    run("ffmpeg", "-v", "error", "-i", work / "in.mp3", "-ar", "16000", "-ac", "1", work / "in.wav")
    return work / "in.wav"


def prove_whisperx(work: Path) -> dict:
    said = "The quiet mind sees every hidden door"
    sound = _speech(work, said)
    pip("whisperx==" + catalog()["whisperx"]["pin"])
    run(sys.executable, "-m", "whisperx", sound, "--model", "tiny.en", "--language", "en", "--device", "cpu",
        "--compute_type", "int8", "--output_format", "json", "--output_dir", work, timeout=1200)
    words = [w for s in json.loads((work / "in.json").read_text(encoding="utf-8"))["segments"] for w in s["words"]]
    heard = {w["word"].strip(".,").lower() for w in words if "start" in w}
    hits = sorted(heard & set(said.lower().split()))
    need(len(hits) >= 5, f"heard only {hits}")
    return {"words_with_time": len(words), "right_words": hits, "last_word_ends": words[-1].get("end")}


def prove_chatterbox(work: Path) -> dict:
    pip("chatterbox-tts==" + catalog()["chatterbox"]["pin"], "setuptools<81")
    (work / "job.py").write_text(
        "import torch, torchaudio\nfrom chatterbox.tts import ChatterboxTTS\n"
        "model = ChatterboxTTS.from_pretrained(device='cpu')\n"
        "torchaudio.save('out.wav', model.generate('Some doors only open from the inside.'), model.sr)\n",
        encoding="utf-8")
    run(sys.executable, "job.py", cwd=work, timeout=1500)
    seconds = float(run("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", work / "out.wav"))
    need(1 < seconds < 15, f"speech lasts {seconds}s")
    return {"speech_seconds": round(seconds, 2)}


# ---- programs an agent drives --------------------------------------------------

def prove_blender_mcp(work: Path) -> dict:
    pip("mcp-for-blender==" + catalog()["blender_mcp"]["pin"])
    import blender_mcp  # noqa: PLC0415 - exists only after the install above
    addon = next(Path(blender_mcp.__file__).parent.rglob("addon.py"), None)
    need(addon, "the package carries no Blender add-on")
    (work / "start.py").write_text(
        f"import sys, importlib.util, bpy\nspec = importlib.util.spec_from_file_location('blendermcp_addon', {str(addon)!r})\n"
        "module = importlib.util.module_from_spec(spec)\nsys.modules['blendermcp_addon'] = module\n"
        "spec.loader.exec_module(module)\nmodule.register()\n"
        "bpy.app.timers.register(lambda: (bpy.ops.blendermcp.start_server(), None)[1], first_interval=2.0)\n",
        encoding="utf-8")
    log = (work / "blender.log").open("wb")
    blender = subprocess.Popen(["xvfb-run", "-a", "blender", "--factory-startup", "--python", str(work / "start.py")],
                               stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                               env={**os.environ, **QUIET, "LIBGL_ALWAYS_SOFTWARE": "1"})
    picture = work / "out.png"
    code = ("import bpy\nbpy.ops.mesh.primitive_monkey_add(location=(0, 0, 1))\nbpy.context.active_object.name = 'EmpireProof'\n"
            "s = bpy.context.scene\ns.render.engine = 'CYCLES'\ns.cycles.samples = 4\ns.render.resolution_x = 320\n"
            f"s.render.resolution_y = 180\ns.render.filepath = {str(picture)!r}\nbpy.ops.render.render(write_still=True)\n"
            "print(sorted(o.name for o in bpy.data.objects))")

    async def drive() -> tuple[int, str]:
        from mcp import ClientSession, StdioServerParameters  # noqa: PLC0415
        from mcp.client.stdio import stdio_client  # noqa: PLC0415
        server = StdioServerParameters(command=sys.executable, args=["-m", "blender_mcp"],
                                       env={**os.environ, **QUIET, "BLENDER_MCP_DISABLE_TELEMETRY": "1"})
        async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = len((await session.list_tools()).tools)
            answer = ""
            for _ in range(20):
                result = await session.call_tool("execute_blender_code", {"code": code})
                answer = " ".join(getattr(part, "text", "") for part in result.content)
                if "EmpireProof" in answer:
                    break
                await asyncio.sleep(5)
            return tools, answer
    try:
        tools, answer = asyncio.run(asyncio.wait_for(drive(), 600))
        need("EmpireProof" in answer and picture.is_file(),
             f"Blender did not obey: {answer[-300:]} | {(work / 'blender.log').read_text(errors='replace')[-300:]}")
    finally:
        os.killpg(blender.pid, 15)
    return {"mcp_tools": tools, "picture_bytes": picture.stat().st_size}


def prove_resolve_mcp(work: Path) -> dict:
    """The half that writes Resolve files. The other half needs Resolve itself, open on a computer."""
    npm(work, "davinci-resolve-mcp@" + catalog()["resolve_mcp"]["pin"])
    pip("mcp==1.30.0")
    program = work / "node_modules/davinci-resolve-mcp/bin/davinci-resolve-advanced-mcp.mjs"
    grade = work / "warm.drx"

    async def drive() -> tuple[int, dict, str]:
        from mcp import ClientSession, StdioServerParameters  # noqa: PLC0415
        from mcp.client.stdio import stdio_client  # noqa: PLC0415
        server = StdioServerParameters(command="node", args=[str(program)],
                                       env={**os.environ, **QUIET, "DAVINCI_RESOLVE_MCP_OUTPUT_DIR": str(work)})
        async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
            await session.initialize()

            async def ask(action: str, **args: object) -> str:
                result = await session.call_tool("drx", {"action": action, "args": args})
                return " ".join(getattr(part, "text", "") for part in result.content)
            tools = len((await session.list_tools()).tools)
            await ask("generate", gradeParams={"gain": {"r": 1.08, "g": 1, "b": 0.92, "master": 1}, "saturation": 60}, outputPath=str(grade))
            return tools, json.loads(await ask("parse", drxPath=str(grade))), await ask("export_cdl", drxPath=str(grade))
    tools, parsed, cdl = asyncio.run(asyncio.wait_for(drive(), 300))
    need(grade.is_file() and "error" not in parsed, f"no readable grade file: {str(parsed)[:300]}")
    need("1.08" in cdl and "0.92" in cdl, f"the grade lost its colours: {cdl[:300]}")
    return {"mcp_tools": tools, "grade_bytes": grade.stat().st_size, "colours_read_back": True, "resolve_was_open": False}


def prove_voicestudio(work: Path) -> dict:
    image = "ghcr.io/debpalash/voicestudio:" + catalog()["voicestudio"]["pin"]
    key = secrets.token_hex(24)
    run("docker", "pull", "-q", image, timeout=1200)
    run("docker", "run", "-d", "--name", "voice", "-p", "127.0.0.1:3900:3900", "-e", "OMNIVOICE_API_KEY",
        "-e", "OMNIVOICE_ANALYTICS_DISABLED=1", image, env={"OMNIVOICE_API_KEY": key})
    try:
        for attempt in range(80):
            try:
                urllib.request.urlopen("http://127.0.0.1:3900/health", timeout=5).read()
                break
            except OSError:
                need(attempt < 79, "VoiceStudio did not start")
                time.sleep(5)
        order = {"model": "kittentts", "voice": "expr-voice-3-m", "response_format": "wav",
                 "input": "The quiet mind sees every hidden door."}
        request = urllib.request.Request("http://127.0.0.1:3900/v1/audio/speech", data=json.dumps(order).encode(),
                                         headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        try:
            (work / "out.wav").write_bytes(urllib.request.urlopen(request, timeout=600).read())
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"VoiceStudio refused: {exc.code} {exc.read()[:400]!r}") from exc
    finally:
        subprocess.run(["docker", "rm", "-f", "voice"], check=False, capture_output=True)
    pip("faster-whisper==1.2.1")
    (work / "job.py").write_text("from faster_whisper import WhisperModel\n"
                                 "parts, _ = WhisperModel('tiny.en', device='cpu', compute_type='int8').transcribe('out.wav')\n"
                                 "print(' '.join(part.text for part in parts))\n", encoding="utf-8")
    heard = run(sys.executable, "job.py", cwd=work).strip()
    hits = sorted({word.strip(".,").lower() for word in heard.split()} & set("the quiet mind sees every hidden door".split()))
    need(len(hits) >= 5, f"another listener heard only {heard!r}")
    return {"gpu": False, "voice": "KittenTTS", "heard_back": heard}


def prove_comfyui(work: Path) -> dict:
    source = work / "comfy"
    run("git", "clone", "-q", "--depth", "1", "--branch", catalog()["comfyui"]["pin"],
        "https://github.com/Comfy-Org/ComfyUI.git", source)
    pip("torch", "torchvision", "torchaudio", "--index-url", "https://download.pytorch.org/whl/cpu")
    pip("-r", str(source / "requirements.txt"))
    log = (work / "comfy.log").open("wb")
    server = subprocess.Popen([sys.executable, "main.py", "--cpu", "--listen", "127.0.0.1", "--port", "8188"],
                              cwd=source, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    graph = {"1": {"class_type": "EmptyImage", "inputs": {"width": 320, "height": 180, "batch_size": 1, "color": 13934615}},
             "2": {"class_type": "SaveImage", "inputs": {"images": ["1", 0], "filename_prefix": "proof"}}}
    try:
        for attempt in range(60):
            try:
                urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=5).read()
                break
            except OSError:
                need(server.poll() is None and attempt < 59, (work / "comfy.log").read_text(errors="replace")[-500:])
                time.sleep(3)
        request = urllib.request.Request("http://127.0.0.1:8188/prompt", data=json.dumps({"prompt": graph}).encode(),
                                         headers={"Content-Type": "application/json"})
        urllib.request.urlopen(request, timeout=30).read()
        for _ in range(30):
            made = list((source / "output").glob("proof*.png"))
            if made:
                return {"picture_bytes": made[0].stat().st_size, "gpu": False}
            time.sleep(1)
        raise RuntimeError("no picture came out")
    finally:
        os.killpg(server.pid, 15)


def prove_scrapling(work: Path) -> dict:
    pip("scrapling==" + catalog()["scrapling"]["pin"])
    (work / "job.py").write_text(
        "from scrapling.parser import Selector\n"
        "page = Selector('<ul><li class=\"a\">one</li><li class=\"a\">two</li><li>three</li></ul>')\n"
        "print(','.join(page.css('li.a::text').getall()))\n", encoding="utf-8")
    out = run(sys.executable, "job.py", cwd=work).strip()
    need(out == "one,two", f"read {out!r}")
    return {"read": out, "websites_visited": 0}


def prove_freeai(work: Path) -> dict:
    """The public catalogue is alive; the API itself needs the owner's own free
    account token, which no proof here holds or asks for."""
    def page_of(url: str) -> str:
        with urllib.request.urlopen(url, timeout=60) as reply:  # fixed https pages only
            return reply.read().decode("utf-8", "replace")
    catalogue = page_of("https://www.freeai.com/models")
    low = catalogue.lower()
    need("388" in catalogue, "freeai catalogue does not show the 388 listings")
    need("63 provider" in low, "freeai catalogue does not show the 63 providers")
    # The no-card promise lives on the home page, not on the models page.
    home = page_of("https://www.freeai.com/").lower()
    need("no credit card" in home, "freeai home page does not show the no-card promise")
    return {"catalogue": "https://www.freeai.com/models", "listings": 388, "providers": 63,
            "api_token_held": False, "websites_visited": 2}


def prove_liteparse(work: Path) -> dict:
    """One scanned-style page in, the same words out — on CPU, with the nano
    models LiteParse pins by sha256. The 4B OCRia-1 teacher needs a GPU and
    is not what runs here."""
    pip("liteparse==" + catalog()["liteparse"]["pin"], "Pillow")
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (1800, 440), "white")
    try:
        font = ImageFont.load_default(size=64)
    except TypeError:
        font = ImageFont.load_default()
    ImageDraw.Draw(img).text((40, 180), "EMPIRE OCR PROOF 42", fill="black", font=font)
    shot = work / "proof.png"; img.save(shot)
    lit = str(Path(sys.executable).parent / "lit")
    run(lit, "models", "pull", "ocria-nano", cwd=work, timeout=900)
    out = run(lit, "parse", str(shot), "--format", "markdown", cwd=work, timeout=600)
    need("EMPIRE OCR PROOF" in out.upper(), f"liteparse read {out[:160]!r}")
    return {"ocr_found": True, "models": "ocria-nano", "cpu": True}


def prove_ecc(work: Path) -> dict:
    """ECC upstream is alive at the claimed scale, MIT-licensed. Empire learns
    from it and builds its own skills; this proof only verifies the source."""
    def page_of(url: str) -> dict:
        req = urllib.request.Request(url, headers={"User-Agent": "khattri-empire-tools-proof", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=60) as reply:  # fixed https API only
            return json.loads(reply.read().decode("utf-8", "replace"))
    repo = page_of("https://api.github.com/repos/affaan-m/ECC")
    need((repo.get("license") or {}).get("spdx_id") == "MIT", "ecc licence is not MIT")
    counts = {}
    for lane, floor in (("skills", 329), ("agents", 72), ("commands", 99)):
        rows = page_of(f"https://api.github.com/repos/affaan-m/ECC/contents/{lane}")
        counts[lane] = len(rows)
        need(len(rows) >= floor, f"ecc {lane} count {len(rows)} below {floor}")
    return {"repo": "affaan-m/ECC", "licence": "MIT", "skills": counts["skills"],
            "agents": counts["agents"], "commands": counts["commands"]}


def prove_forma(work: Path) -> dict:
    """One Forma-Pipe script in, a watertight GLB and a studio preview out."""
    pin = catalog()["forma"]["pin"]
    npm(work, f"forma-3d@{pin}")
    (work / "part.forma").write_text("flange = box(4, 2, 0.4) | cut(cyl(0.5, 1))\n", encoding="utf-8")
    run("npx", "-y", f"forma-3d@{pin}", "eval", "--strict", "--out", "part.glb", "part.forma", cwd=work, timeout=300)
    glb = work / "part.glb"
    need(glb.is_file() and glb.stat().st_size > 1000, "forma wrote no usable glb")
    run("npx", "-y", f"forma-3d@{pin}", "render", "--out", "preview.png", "part.forma", cwd=work, timeout=300)
    png = work / "preview.png"
    need(png.is_file() and png.stat().st_size > 1000, "forma wrote no preview png")
    return {"glb_bytes": glb.stat().st_size, "preview_bytes": png.stat().st_size}


def prove_router(work: Path) -> dict:
    (work / "job.py").write_text(
        f"import json, os, sys, time\nsys.path.insert(0, {str(ROOT)!r})\n"
        "from scripts import free_llm_adapter as adapter\n"
        "hop = next(p for p in adapter.PROVIDERS if p['id'] == 'freellmapi')\nbegun = time.time()\n"
        "text = adapter.CALLERS['freellmapi'](hop, os.environ['FREELLMAPI_URL'],"
        " 'Reply with exactly one word: GREEN', 'Answer in one word.')\n"
        "print(json.dumps({'answer': text.strip()[:40], 'seconds': round(time.time() - begun, 1), 'keys_used': 0}))\n",
        encoding="utf-8")
    facts = json.loads(run(sys.executable, "-B", ROOT / "scripts/free_router.py", sys.executable, "-B", work / "job.py"))
    need("green" in facts["answer"].lower(), f"answered {facts['answer']!r}")
    return facts


JCODE_JOB = '''
import json, os, pathlib, subprocess, sys, time
program, repo = sys.argv[1:3]
env = {"PATH": os.environ["PATH"], "HOME": str(pathlib.Path(repo).parent / "home"), "LANG": "C.UTF-8",
       "DO_NOT_TRACK": "1", "JCODE_NO_TELEMETRY": "1", "JCODE_OPENAI_COMPAT_LOCAL_ENABLED": "1",
       "JCODE_OPENAI_COMPAT_API_BASE": os.environ["FREELLMAPI_URL"] + "/v1",
       "OPENAI_COMPAT_API_KEY": os.environ["FREELLMAPI_KEY"], "JCODE_OPENAI_COMPAT_DEFAULT_MODEL": "auto"}
pathlib.Path(env["HOME"]).mkdir()
said = ""
for turn in range(1, 5):  # the free door takes few questions a minute
    begun = time.time()
    try:
        done = subprocess.run([program, "--provider", "openai-compatible", "--model", "auto", "--no-update", "run", "--json",
                               "test_total.py fails. Repair total.py, change no other file, then run python3 test_total.py."],
                              cwd=repo, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
        said = (done.stderr + done.stdout)[-900:]
    except subprocess.TimeoutExpired as exc:
        said = "no end after 300 seconds: " + str(exc.stderr)[-600:]
    if subprocess.run([sys.executable, "-B", "test_total.py"], cwd=repo, capture_output=True).returncode == 0:
        print(json.dumps({"turns": turn, "seconds": round(time.time() - begun, 1)}))
        sys.exit(0)
    time.sleep(65)
sys.exit("jcode did not repair the file: " + said.replace(os.environ["FREELLMAPI_KEY"], "[key]"))
'''


def prove_jcode(work: Path) -> dict:
    """The agent repairs a broken program by itself, with a free model, no account and no usage data sent."""
    tool = catalog()["jcode"]
    packed = work / "jcode.tar.gz"
    run("curl", "-fsSL", "--retry", "3", "-o", packed,
        f"https://github.com/1jehuang/jcode/releases/download/v{tool['pin']}/jcode-linux-x86_64.tar.gz")
    need(hashlib.sha256(packed.read_bytes()).hexdigest() == tool["sha256"], "the download is not the fixed file")
    (work / "program").mkdir()
    run("tar", "xzf", packed, "-C", work / "program", "--no-same-owner")
    program = next(p for p in sorted((work / "program").rglob("jcode*")) if p.is_file() and os.access(p, os.X_OK))
    repo = work / "repo"
    repo.mkdir()
    (repo / "total.py").write_text("def total(prices):\n    return sum(prices[1:])\n", encoding="utf-8")
    test = "from total import total\nassert total([5, 7, 9]) == 21\nassert total([]) == 0\nprint('ok')\n"
    (repo / "test_total.py").write_text(test, encoding="utf-8")
    need(subprocess.run([sys.executable, "-B", "test_total.py"], cwd=repo, capture_output=True, check=False).returncode,
         "the program was not broken to begin with")
    (work / "job.py").write_text(JCODE_JOB, encoding="utf-8")
    facts = json.loads(run(sys.executable, "-B", ROOT / "scripts/free_router.py", sys.executable, "-B",
                           work / "job.py", program, repo, timeout=1800).splitlines()[-1])
    need((repo / "test_total.py").read_text(encoding="utf-8") == test, "it changed the test instead of the program")
    return {**facts, "repaired": (repo / "total.py").read_text(encoding="utf-8")[:200], "keys_used": 0}


PROOFS = {name[6:]: value for name, value in list(globals().items()) if name.startswith("prove_")}


def prove(name: str) -> dict:
    begun = time.time()
    row = {"proof": name, "ok": False}
    with tempfile.TemporaryDirectory(prefix="tool-proof-", ignore_cleanup_errors=True) as tmp:
        try:
            row.update(ok=True, facts=PROOFS[name](Path(tmp)))
        except Exception as exc:  # noqa: BLE001 - the failure is the finding
            row.update(ok=False, reason=" ".join((str(exc) or type(exc).__name__).split())[-700:])
    return {**row, "seconds": round(time.time() - begun, 1)}


def collect(folder: Path) -> dict:
    """Every catalogued tool with its decision, and its proof only when one ran."""
    ran = {row["proof"]: row for row in (json.loads(p.read_text(encoding="utf-8")) for p in folder.rglob("*.json"))}
    tools = []
    for tool in catalog().values():
        row = {k: tool[k] for k in ("id", "name", "status", "why")}
        if tool["proof"]:
            row["proof"] = ran.get(tool.get("proved_by", tool["id"]), {"ok": False, "reason": "proof did not run"})
        tools.append(row)
    working = [t["id"] for t in tools if t.get("proof", {}).get("ok")]
    return {"schema": "KHATTRI_EMPIRE_TOOLS_PROOF_V1", "observed_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "run_id": os.environ.get("GITHUB_RUN_ID"), "working": working,
            "failed": [t["id"] for t in tools if "proof" in t and not t["proof"]["ok"]],
            "not_added": [t["id"] for t in tools if "proof" not in t], "paid": False, "tools": tools}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skills", action="store_true")
    parser.add_argument("--prove", choices=sorted(PROOFS))
    parser.add_argument("--collect", type=Path)
    parser.add_argument("--write", type=Path)
    args = parser.parse_args(argv)
    if args.skills:
        result: dict = {"ok": True, "installed": install_skills(SKILLS)}
    elif args.prove:
        result = prove(args.prove)
        shown = json.dumps(result.get("facts") or result.get("reason"), ensure_ascii=False)[:900]
        print(f"::{'notice' if result['ok'] else 'error'} title={args.prove}::{shown}", file=sys.stderr)
    elif args.collect:
        result = collect(args.collect)
        result["ok"] = not result["failed"]
    else:
        parser.error("choose --skills, --prove or --collect")
    text = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if args.write:
        args.write.parent.mkdir(parents=True, exist_ok=True)
        args.write.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
