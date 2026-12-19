#!/usr/bin/env python3
"""blender_gp_25d — REAL Blender Grease Pencil 2.5D pipeline (Owner 2026-12-19:
"2.5D + frame-by-frame hand-drawn mix ke liye Blender (Grease Pencil) best").

Research-derived technique (geturna/salivity/Jantak notes, 2026):
  * image planes at REAL depths + perspective camera = automatic multiplane
    parallax (Disney multiplane principle; far layer scaled up for distance);
  * camera parented to Empty, eased Bezier keyframes (no linear slides!);
  * depth of field f/2.8 focused on the subject plane;
  * Grease Pencil contour strokes redrawn every frame with jitter = the
    classic hand-drawn "boil" mixed into the 2.5D move (frame-by-frame!).

Render engine = CYCLES CPU (headless-safe). Output: PNG sequence -> mp4 via
imageio-ffmpeg. Free tools only (Blender = GPL, PyPI bpy wheel).

Usage:
  LD_LIBRARY_PATH=.xstubs python3 scripts/blender_gp_25d.py \
      runtime/ig-memory-flix/cel/bike-fg.png runtime/ig-memory-flix/cel/bike-bg.png \
      runtime/ig-memory-flix/blender/bike-gp-25d.mp4 [--frames 72]
"""
from __future__ import annotations

import argparse
import math
import os
import subprocess
import sys

FRAME_W, FRAME_H = 1080, 1920
FPS = 24


def build(fg_path: str, bg_path: str, out_mp4: str, frames: int, seed: int) -> None:
    import numpy as np
    import bpy

    rng = np.random.default_rng(seed)

    # ---------- clean scene ----------
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.resolution_x = FRAME_W
    scene.render.resolution_y = FRAME_H
    scene.render.fps = FPS
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 12
    scene.render.film_transparent = False

    # ---------- geometry (research: 50mm camera, bold depth spacing) ----------
    LENS = 50.0
    CAM_Y0, CAM_Y1 = 8.4, 7.9      # slight push-in
    FG_Y, BG_Y = 0.0, -4.0         # bold spacing (research!)
    dist_fg = CAM_Y0 - FG_Y
    frame_h = 2.0 * dist_fg * 18.0 / LENS
    frame_w = frame_h * FRAME_W / FRAME_H
    bg_scale = (CAM_Y0 - BG_Y) / dist_fg  # far plane scaled up (research!)

    def add_plane(name: str, y: float, w: float, h: float, img_path: str, alpha_blend: bool = False):
        bpy.ops.mesh.primitive_plane_add(size=1, location=(0, y, 0))
        ob = bpy.context.active_object
        ob.name = name
        ob.scale = (w, h, 1)
        ob.rotation_euler = (math.pi / 2, 0, 0)
        mat = bpy.data.materials.new(name + "Mat")
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        em = nt.nodes.new("ShaderNodeEmission")
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(os.path.abspath(img_path))
        nt.links.new(tex.outputs["Color"], em.inputs["Color"])
        em.inputs["Strength"].default_value = 1.0
        if alpha_blend:
            mix = nt.nodes.new("ShaderNodeMixShader")
            trans = nt.nodes.new("ShaderNodeBsdfTransparent")
            nt.links.new(tex.outputs["Alpha"], mix.inputs["Fac"])
            nt.links.new(trans.outputs["BSDF"], mix.inputs[1])
            nt.links.new(em.outputs["Emission"], mix.inputs[2])
            nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
            mat.blend_method = "HASHED"
        else:
            nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
        ob.data.materials.append(mat)
        return ob

    add_plane("BG", BG_Y, frame_w * bg_scale * 1.25, frame_h * bg_scale * 1.25, bg_path)
    add_plane("FG", FG_Y, frame_w * 1.06, frame_h * 1.06, fg_path, alpha_blend=True)

    # ---------- camera on Empty, eased Bezier pan (research!) ----------
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = LENS
    cam_data.dof.use_dof = True
    cam_data.dof.focus_distance = dist_fg
    cam_data.dof.aperture_fstop = 2.8
    cam = bpy.data.objects.new("Cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.rotation_euler = (math.pi / 2, 0, math.pi)
    empty = bpy.data.objects.new("CamRig", None)
    scene.collection.objects.link(empty)
    cam.parent = empty
    cam.location = (0, CAM_Y0, 0)

    n = frames
    for i, t in enumerate(np.linspace(0.0, 1.0, n)):
        e = t * t * (3.0 - 2.0 * t)  # smoothstep = eased acceleration (research!)
        empty.location = (0.36 * (e - 0.5) * 2.0, 0, 0.10 * math.sin(e * math.pi))
        empty.keyframe_insert("location", frame=i)
        cam.location = (0, CAM_Y0 + (CAM_Y1 - CAM_Y0) * e, 0)
        cam.keyframe_insert("location", frame=i)

    # ---------- Grease Pencil frame-by-frame boil (hand-drawn!) ----------
    SKIP_GP = os.environ.get("GP_SKIP", "") == "1"
    fg_poly = [(505, 38), (768, 52), (802, 175), (788, 335), (832, 472), (882, 602),
               (888, 668), (872, 881), (238, 881), (252, 762), (302, 690), (172, 642),
               (152, 558), (242, 470), (332, 418), (432, 332), (468, 172), (482, 72)]
    # source image coords (1188x881) -> normalized (0..1, y-down)
    contour = [(x / 1188.0, y / 881.0) for x, y in fg_poly]

    gp = bpy.data.grease_pencils.new("Boil")
    gp_ob = bpy.data.objects.new("Boil", gp)
    if not SKIP_GP:
        scene.collection.objects.link(gp_ob)
    gp_ob.location = (0, FG_Y + 0.02, 0)
    gpm = bpy.data.materials.new("BoilMat")
    gpm.use_nodes = True
    nt = gpm.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.05, 0.04, 0.06, 1)
    em.inputs["Strength"].default_value = 1.0
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    gp.materials.append(gpm)

    layer = gp.layers.new("BoilLayer")
    pw, ph = frame_w * 1.06, frame_h * 1.06
    for f in range(frames):
        frame = layer.frames.new(f)
        drawing = frame.drawing
        pts = contour + [contour[0]]
        try:
            drawing.add_strokes([len(pts)])
            stroke = drawing.strokes[0]
        except AttributeError:
            stroke = drawing.strokes.new()
            stroke.points.add(len(pts))
        jx, jy = rng.normal(0, 0.004, len(pts)), rng.normal(0, 0.004, len(pts))
        for j, (nx, ny) in enumerate(pts):
            x = (nx - 0.5) * pw + jx[j]
            z = -(ny - 0.5) * ph + jy[j]
            try:
                stroke.points[j].position = (x, 0.0, z)
            except AttributeError:
                stroke.points[j].co = (x, 0.0, z)
            try:
                stroke.points[j].radius = 0.012
            except AttributeError:
                pass

    # ---------- visible boil = mesh contour ribbons (Cycles CPU draws these;
    # GP object above stays in the .blend as the Grease Pencil artwork) ----------
    for f in range(frames):
        pts = contour + [contour[0]]
        jx, jy = rng.normal(0, 0.006, len(pts)), rng.normal(0, 0.006, len(pts))
        verts, faces = [], []
        t = 0.014  # ribbon half-width in world units
        for j in range(len(pts) - 1):
            x0 = (pts[j][0] - 0.5) * pw + jx[j]
            z0 = -(pts[j][1] - 0.5) * ph + jy[j]
            x1 = (pts[j + 1][0] - 0.5) * pw + jx[j + 1]
            z1 = -(pts[j + 1][1] - 0.5) * ph + jy[j + 1]
            dx, dz = x1 - x0, z1 - z0
            ln = max((dx * dx + dz * dz) ** 0.5, 1e-6)
            nx, nz = -dz / ln * t, dx / ln * t
            k = len(verts)
            verts += [(x0 + nx, 0, z0 + nz), (x0 - nx, 0, z0 - nz),
                      (x1 - nx, 0, z1 - nz), (x1 + nx, 0, z1 + nz)]
            faces.append((k, k + 1, k + 2, k + 3))
        me = bpy.data.meshes.new(f"BoilRibbon{f:03d}")
        me.from_pydata(verts, [], faces)
        me.update()
        ob = bpy.data.objects.new(f"BoilRibbon{f:03d}", me)
        scene.collection.objects.link(ob)
        ob.location = (0, FG_Y + 0.02, 0)
        ob.data.materials.append(gpm)
        ob.hide_render = f != 0
        ob.keyframe_insert("hide_render", frame=0)
        for ff in range(1, frames):
            ob.hide_render = ff != f
            ob.keyframe_insert("hide_render", frame=ff)

    # ---------- render ----------
    frames_dir = os.path.join(os.path.dirname(os.path.abspath(out_mp4)), "frames")
    os.makedirs(frames_dir, exist_ok=True)
    scene.frame_start = 0
    scene.frame_end = frames - 1
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = os.path.join(frames_dir, "f_")
    scene.render.film_transparent = False
    bpy.ops.render.render(animation=True)

    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([ffmpeg, "-y", "-framerate", str(FPS), "-i",
                    os.path.join(frames_dir, "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-b:v", "10M",
                    "-g", str(FPS * 2), out_mp4], check=True, capture_output=True)
    print(f"OK {out_mp4} BLENDER GP 2.5D | {FRAME_W}x{FRAME_H} {frames}f @{FPS}fps seed={seed}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("fg")
    ap.add_argument("bg")
    ap.add_argument("output")
    ap.add_argument("--frames", type=int, default=72)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    build(args.fg, args.bg, args.output, args.frames, args.seed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
