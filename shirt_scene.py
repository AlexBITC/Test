"""VVS-Club Shirt an der Waescheleine - Blender-Szene, headless.

Stufen (Argumente nach "--"):
  build                     Szene bauen, Stoffsimulation backen, output/work/shirt.blend speichern
  render --engine cycles|eevee [--frame N] [--pct P] [--samples S] [--tag NAME]
                            ohne --frame: ganze Animation rendern und als MP4 kodieren

Beispiele:
  blender -b -P shirt_scene.py -- build
  blender -b output/work/shirt.blend -P shirt_scene.py -- render --engine cycles --frame 180 --pct 50 --samples 64 --tag test
  blender -b output/work/shirt.blend -P shirt_scene.py -- render --engine eevee --pct 50 --tag preview
  blender -b output/work/shirt.blend -P shirt_scene.py -- render --engine cycles --pct 100 --samples 128 --tag final
"""
import argparse
import json
import math
import os
import subprocess
import sys
import time
import urllib.request

import bmesh
import bpy
from mathutils import Vector, geometry, noise

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "output")
WORK = os.path.join(OUT, "work")
PRINT_PNG = os.path.join(ROOT, "vvs-club-print.png")
HDRI_ID = "venice_sunset"  # Poly Haven, CC0, Greg Zaal
HDRI_PATH = os.path.join(ROOT, "assets", "hdri", f"{HDRI_ID}_4k.hdr")

FPS = 30
SETTLE = 60                      # Vorlauf, damit der Stoff zur Ruhe kommt
F_START, F_END = SETTLE + 1, SETTLE + 8 * FPS   # 61..300 = 240 Frames = 8 s

# Schnitt (Meter). Z=0 Saum, X nach rechts, Kamera bei -Y schaut auf den Ruecken.
H = 0.013                        # Kantenlaenge Simulationsnetz
HALF_W = 0.30                    # Brustbreite 60 cm (oversized)
HPS = (0.10, 0.762)              # hoechster Schulterpunkt
SHOULDER = (0.33, 0.750)         # tiefe Schulternaht (drop shoulder)
NECK_CENTER_Z = 0.744
ARMPIT = (0.30, 0.505)
SLEEVE_ANGLE = math.radians(-40)
SLEEVE_TOP_LEN = 0.23
CUFF_W = 0.18
BULGE = 0.012                    # Abstand Vorder-/Rueckenteil in der Mitte

PRINT_W = 0.40                   # Druckbreite 40 cm
PRINT_TOP_BELOW_NECK = 0.135

PIN_X = 0.25                     # Klammern nahe der Schulternaht
LINE_Z = 0.7575

# HDRI: Sonne liegt bei u=0.60, v=0.52 (3 Grad ueber Horizont).
# Kamera schaut auf u=0.40 (offenes Wasser), HDRI-Sonne 72 Grad rechts hinten (Gluehen am Bildrand).
# Die Sonnenlampe kommt von rechts vorn (SUN_FROM_VIEW), damit Streiflicht den Ruecken trifft.
SUN_FROM_VIEW = 125.0
SUN_ELEV = 10.0
HDRI_SUN_U = 0.60
HDRI_VIEW_U = 0.40


# ----------------------------------------------------------------- helpers
def smoothstep(e0, e1, x):
    t = min(max((x - e0) / (e1 - e0), 0.0), 1.0)
    return t * t * (3 - 2 * t)


def seg_dist(p, a, b):
    ax, az = a
    bx, bz = b
    px, pz = p
    vx, vz = bx - ax, bz - az
    l2 = vx * vx + vz * vz
    t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((px - ax) * vx + (pz - az) * vz) / l2))
    dx, dz = ax + t * vx - px, az + t * vz - pz
    return math.hypot(dx, dz)


def point_in_poly(p, poly):
    x, z = p
    inside = False
    n = len(poly)
    for i in range(n):
        x1, z1 = poly[i]
        x2, z2 = poly[(i + 1) % n]
        if (z1 > z) != (z2 > z):
            xi = x1 + (z - z1) * (x2 - x1) / (z2 - z1)
            if x < xi:
                inside = not inside
    return inside


def outline_segments():
    """Geschlossene Kontur gegen den Uhrzeigersinn (in X/Z), mit Typ je Abschnitt."""
    d = (math.cos(SLEEVE_ANGLE), math.sin(SLEEVE_ANGLE))
    n = (-abs(d[1]), -abs(d[0]))
    c1 = (SHOULDER[0] + SLEEVE_TOP_LEN * d[0], SHOULDER[1] + SLEEVE_TOP_LEN * d[1])
    c2 = (c1[0] + CUFF_W * n[0], c1[1] + CUFF_W * n[1])

    def mirror(pts):
        return [(-x, z) for x, z in pts]

    def neck(x0, x1, steps=24):
        pts = []
        for i in range(steps + 1):
            x = x0 + (x1 - x0) * i / steps
            z = NECK_CENTER_Z + (HPS[1] - NECK_CENTER_Z) * (abs(x) / HPS[0]) ** 2
            pts.append((x, z))
        return pts

    segs = [
        ("open", [(-HALF_W, 0.0), (HALF_W, 0.0)]),                 # Saum
        ("seam", [(HALF_W, 0.0), ARMPIT]),                          # Seitennaht
        ("seam", [ARMPIT, c2]),                                     # Aermel unten
        ("open", [c2, c1]),                                         # Aermelbuendchen
        ("seam", [c1, SHOULDER]),                                   # Aermel oben
        ("seam", [SHOULDER, HPS]),                                  # Schulter
        ("open", neck(HPS[0], -HPS[0])),                            # Halsausschnitt
        ("seam", mirror([HPS, SHOULDER])),
        ("seam", mirror([SHOULDER, c1])),
        ("open", mirror([c1, c2])),
        ("seam", mirror([c2, ARMPIT])),
        ("seam", mirror([ARMPIT, (HALF_W, 0.0)])),
    ]
    return segs


def resample(segs, h):
    """Konturpunkte im Abstand ~h. Liefert Punkte, Flag 'liegt auf Naht', Naht-Strecken."""
    pts, on_seam = [], []
    seam_lines = []
    for kind, poly in segs:
        if kind == "seam":
            seam_lines += [(poly[i], poly[i + 1]) for i in range(len(poly) - 1)]
        # Polylinie gleichmaessig abtasten
        lens = [math.dist(poly[i], poly[i + 1]) for i in range(len(poly) - 1)]
        total = sum(lens)
        n = max(1, round(total / h))
        for k in range(n):  # Endpunkt gehoert zum naechsten Abschnitt
            s = total * k / n
            i = 0
            while i < len(lens) - 1 and s > lens[i]:
                s -= lens[i]
                i += 1
            t = s / lens[i] if lens[i] else 0
            a, b = poly[i], poly[i + 1]
            p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            pts.append(p)
            on_seam.append(kind == "seam")
    # Eckpunkte: Punkt k ist Start von Abschnitt j und Ende von Abschnitt j-1
    starts, idx = [], 0
    for kind, poly in segs:
        lens = sum(math.dist(poly[i], poly[i + 1]) for i in range(len(poly) - 1))
        starts.append(idx)
        idx += max(1, round(lens / h))
    for j, s in enumerate(starts):
        prev_kind = segs[j - 1][0]
        if prev_kind == "seam":
            on_seam[s] = True
    return pts, on_seam, seam_lines


def z_top_at(x):
    """Oberkante (Schulterlinie) bei x, fuer Pin-Gruppe."""
    ax = abs(x)
    t = (ax - HPS[0]) / (SHOULDER[0] - HPS[0])
    return HPS[1] + (SHOULDER[1] - HPS[1]) * t


# ----------------------------------------------------------------- shirt
def build_shirt_mesh():
    segs = outline_segments()
    bpts, on_seam, seam_lines = resample(segs, H)
    nb = len(bpts)
    poly = bpts
    edges_b = [(i, (i + 1) % nb) for i in range(nb)]

    # Innenpunkte auf Hex-Gitter
    xs = [p[0] for p in poly]
    zs = [p[1] for p in poly]
    inner = []
    row = 0
    z = min(zs) + H * 0.5
    while z < max(zs):
        off = (H * 0.5) if row % 2 else 0.0
        x = min(xs) + off
        while x < max(xs):
            p = (x, z)
            if point_in_poly(p, poly):
                dmin = min(seg_dist(p, poly[i], poly[(i + 1) % nb]) for i in range(nb))
                if dmin > 0.55 * H:
                    inner.append(p)
            x += H
        z += H * math.sqrt(3) / 2
        row += 1

    # Triangulieren. Kanten zwischen zwei Naht-Punkten, die keine Konturkante sind,
    # wuerden Vorder- und Rueckenteil kurzschliessen (nicht-mannigfaltig) -> Mittelpunkt einfuegen.
    for _it in range(10):
        coords = [Vector((p[0], p[1])) for p in bpts + inner]
        res = geometry.delaunay_2d_cdt(coords, edges_b, [list(range(nb))], 1, 1e-6, True)
        out_v, _out_e, out_f, orig_v = res[0], res[1], res[2], res[3]
        bidx = []
        for ov in orig_v:
            b = [i for i in ov if i < nb]
            bidx.append(b[0] if b else None)
        extra = set()
        for fidx in out_f:
            for k in range(len(fidx)):
                a, b = fidx[k], fidx[(k + 1) % len(fidx)]
                ia, ib = bidx[a], bidx[b]
                if ia is None or ib is None or not (on_seam[ia] and on_seam[ib]):
                    continue
                if (ia - ib) % nb in (1, nb - 1):
                    continue
                m = ((out_v[a].x + out_v[b].x) / 2, (out_v[a].y + out_v[b].y) / 2)
                extra.add((round(m[0], 6), round(m[1], 6)))
        if not extra:
            break
        inner += list(extra)
    print(f"[shirt] Triangulierung nach {_it + 1} Durchlaeufen sauber")

    def seam_dist(p):
        return min(seg_dist(p, a, b) for a, b in seam_lines)

    bm = bmesh.new()
    back, front = [], []
    for i, v in enumerate(out_v):
        p = (v.x, v.y)
        shared = bidx[i] is not None and on_seam[bidx[i]]
        f = 0.0 if shared else smoothstep(0.0, 0.06, seam_dist(p))
        vb = bm.verts.new((p[0], -BULGE * f, p[1]))
        back.append(vb)
        front.append(vb if shared else bm.verts.new((p[0], BULGE * f, p[1])))
    bm.verts.ensure_lookup_table()

    for fidx in out_f:
        # Rueckenteil: Reihenfolge in X/Z gegen Uhrzeigersinn -> Normale zeigt nach -Y (zur Kamera)
        a, b, c = (out_v[k] for k in fidx[:3])
        ccw = (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x) > 0
        order = list(fidx) if ccw else list(reversed(fidx))
        fb = bm.faces.new([back[k] for k in order])
        fb.material_index = 0
        ff = bm.faces.new([front[k] for k in reversed(order)])
        ff.material_index = 1

    # UV: "Print" (Druck auf dem Ruecken, planar, unverzerrt) und "Fabric" (Meter)
    uv_print = bm.loops.layers.uv.new("Print")
    uv_fab = bm.loops.layers.uv.new("Fabric")
    ph = PRINT_W * PRINT_ASPECT_HW()
    top = NECK_CENTER_Z - PRINT_TOP_BELOW_NECK
    x0, z0 = -PRINT_W / 2, top - ph
    for face in bm.faces:
        for loop in face.loops:
            co = loop.vert.co
            loop[uv_print].uv = ((co.x - x0) / PRINT_W, (co.z - z0) / ph) if face.material_index == 0 else (-1.0, -1.0)
            loop[uv_fab].uv = (co.x * 10.0, co.z * 10.0)

    me = bpy.data.meshes.new("Shirt")
    bm.to_mesh(me)
    bm.free()
    me.uv_layers["Print"].active_render = True
    for poly_ in me.polygons:
        poly_.use_smooth = True

    ob = bpy.data.objects.new("Shirt", me)
    bpy.context.scene.collection.objects.link(ob)

    # Pin-Gruppe: Stoff unter den beiden Klammern
    vg = ob.vertex_groups.new(name="pin")
    for v in me.vertices:
        x, z = v.co.x, v.co.z
        for sx in (-PIN_X, PIN_X):
            dx = abs(x - sx)
            if dx < 0.012 and z > z_top_at(x) - 0.030:
                vg.add([v.index], 1.0, "REPLACE")
    print(f"[shirt] {len(me.vertices)} Vertices, {len(me.polygons)} Faces, "
          f"pinned {sum(1 for v in me.vertices if v.groups)}")
    return ob


_print_aspect = None


def PRINT_ASPECT_HW():
    global _print_aspect
    if _print_aspect is None:
        img = bpy.data.images.load(PRINT_PNG, check_existing=True)
        _print_aspect = img.size[1] / img.size[0]
    return _print_aspect


def setup_cloth(ob):
    m = ob.modifiers.new("Cloth", "CLOTH")
    s = m.settings
    s.quality = 10
    s.mass = 0.55                  # schwere Baumwolle (~240 g/m2)
    s.air_damping = 2.0            # ruhiger, weniger Flattern
    s.tension_stiffness = 30
    s.compression_stiffness = 30
    s.shear_stiffness = 12
    s.bending_stiffness = 2.5
    s.tension_damping = 8
    s.compression_damping = 8
    s.shear_damping = 8
    s.bending_damping = 1.0
    s.vertex_group_mass = "pin"
    s.pin_stiffness = 1.0
    c = m.collision_settings
    c.use_collision = False
    c.use_self_collision = True
    c.self_distance_min = 0.004
    c.self_friction = 5
    c.collision_quality = 3
    pc = m.point_cache
    pc.frame_start = 1
    pc.frame_end = F_END
    pc.use_disk_cache = True

    sub = ob.modifiers.new("Subsurf", "SUBSURF")
    sub.levels = 1
    sub.render_levels = 2
    sol = ob.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = 0.0018
    sol.offset = 0.0
    sol.material_offset = 2
    sol.material_offset_rim = 2
    sol.use_even_offset = True


# ----------------------------------------------------------------- materials
def node(nt, kind, loc, **props):
    n = nt.nodes.new(kind)
    n.location = loc
    for k, v in props.items():
        setattr(n, k, v)
    return n


def set_in(n, name, val):
    if name in n.inputs:
        n.inputs[name].default_value = val


def fabric_bump(nt, uvnode, x):
    """Feine Jersey-Struktur + leichte Unruhe; folgt dem Stoff ueber UV."""
    wave = node(nt, "ShaderNodeTexWave", (x, -300), wave_type="BANDS", bands_direction="X")
    set_in(wave, "Scale", 70.0)        # UV in dm -> ~1.4 mm Rippen
    set_in(wave, "Distortion", 1.5)
    set_in(wave, "Detail", 1.0)
    nz = node(nt, "ShaderNodeTexNoise", (x, -520))
    set_in(nz, "Scale", 60.0)
    set_in(nz, "Detail", 4.0)
    mix = node(nt, "ShaderNodeMix", (x + 200, -400), data_type="FLOAT")
    mix.inputs["Factor"].default_value = 0.4
    nt.links.new(wave.outputs["Fac"], mix.inputs["A"])
    nt.links.new(nz.outputs["Fac"], mix.inputs["B"])
    nt.links.new(uvnode.outputs["UV"], wave.inputs["Vector"])
    nt.links.new(uvnode.outputs["UV"], nz.inputs["Vector"])
    bump = node(nt, "ShaderNodeBump", (x + 400, -400))
    bump.inputs["Strength"].default_value = 0.12
    bump.inputs["Distance"].default_value = 0.0004
    nt.links.new(mix.outputs["Result"], bump.inputs["Height"])
    # grossflaechige Farbvariation (gewaschener Look)
    var = node(nt, "ShaderNodeTexNoise", (x, -760))
    set_in(var, "Scale", 1.2)
    set_in(var, "Detail", 3.0)
    nt.links.new(uvnode.outputs["UV"], var.inputs["Vector"])
    return bump, var


def fabric_bsdf(nt, x, y):
    b = node(nt, "ShaderNodeBsdfPrincipled", (x, y))
    set_in(b, "Roughness", 0.88)
    set_in(b, "Sheen Weight", 0.55)
    set_in(b, "Sheen Roughness", 0.45)
    set_in(b, "Sheen Tint", (0.75, 0.75, 0.78, 1.0))
    set_in(b, "Specular IOR Level", 0.25)
    return b


def make_shirt_materials():
    # 0: Ruecken mit Druck, 1: Vorderteil, 2: Innenseite/Kanten
    mats = []
    for name, with_print in (("Shirt_Back", True), ("Shirt_Front", False), ("Shirt_Inner", False)):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        outn = node(nt, "ShaderNodeOutputMaterial", (900, 0))
        uvf = node(nt, "ShaderNodeUVMap", (-900, -400), uv_map="Fabric")
        bump, var = fabric_bump(nt, uvf, -700)
        base = fabric_bsdf(nt, 100, 200)
        # Schwarz mit minimaler Variation
        ramp = node(nt, "ShaderNodeMapRange", (-300, 300))
        nt.links.new(var.outputs["Fac"], ramp.inputs["Value"])
        ramp.inputs["To Min"].default_value = 0.013
        ramp.inputs["To Max"].default_value = 0.022
        comb = node(nt, "ShaderNodeCombineColor", (-100, 300))
        nt.links.new(ramp.outputs["Result"], comb.inputs["Red"])
        nt.links.new(ramp.outputs["Result"], comb.inputs["Green"])
        nt.links.new(ramp.outputs["Result"], comb.inputs["Blue"])
        nt.links.new(comb.outputs["Color"], base.inputs["Base Color"])
        nt.links.new(bump.outputs["Normal"], base.inputs["Normal"])
        if not with_print:
            nt.links.new(base.outputs["BSDF"], outn.inputs["Surface"])
        else:
            uvp = node(nt, "ShaderNodeUVMap", (-900, 600), uv_map="Print")
            tex = node(nt, "ShaderNodeTexImage", (-650, 650), extension="CLIP", interpolation="Cubic")
            tex.image = bpy.data.images.load(PRINT_PNG, check_existing=True)
            tex.image.alpha_mode = "STRAIGHT"
            nt.links.new(uvp.outputs["UV"], tex.inputs["Vector"])
            ink = node(nt, "ShaderNodeBsdfPrincipled", (100, 700))
            set_in(ink, "Roughness", 0.62)
            set_in(ink, "Specular IOR Level", 0.35)
            set_in(ink, "Sheen Weight", 0.15)
            # Druckfarbe leicht vom Stoff durchbrochen
            mul = node(nt, "ShaderNodeMix", (-200, 750), data_type="RGBA", blend_type="MULTIPLY")
            mul.inputs["Factor"].default_value = 0.18
            nt.links.new(tex.outputs["Color"], mul.inputs["A"])
            nt.links.new(var.outputs["Color"], mul.inputs["B"])
            cc = node(nt, "ShaderNodeBrightContrast", (-20, 750))
            cc.inputs["Bright"].default_value = -0.08
            nt.links.new(mul.outputs["Result"], cc.inputs["Color"])
            nt.links.new(cc.outputs["Color"], ink.inputs["Base Color"])
            nt.links.new(bump.outputs["Normal"], ink.inputs["Normal"])
            mixs = node(nt, "ShaderNodeMixShader", (600, 300))
            nt.links.new(tex.outputs["Alpha"], mixs.inputs["Fac"])
            nt.links.new(base.outputs["BSDF"], mixs.inputs[1])
            nt.links.new(ink.outputs["BSDF"], mixs.inputs[2])
            nt.links.new(mixs.outputs["Shader"], outn.inputs["Surface"])
        mats.append(m)
    return mats


def simple_mat(name, color, rough, metallic=0.0, wood=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    set_in(b, "Base Color", (*color, 1.0))
    set_in(b, "Roughness", rough)
    set_in(b, "Metallic", metallic)
    if wood:
        tc = node(nt, "ShaderNodeTexCoord", (-900, 0))
        mp = node(nt, "ShaderNodeMapping", (-700, 0))
        mp.inputs["Scale"].default_value = (1.0, 1.0, 18.0)
        nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
        wave = node(nt, "ShaderNodeTexWave", (-500, 0), wave_type="RINGS", rings_direction="Z")
        set_in(wave, "Scale", 60.0)
        set_in(wave, "Distortion", 6.0)
        set_in(wave, "Detail", 3.0)
        nt.links.new(mp.outputs["Vector"], wave.inputs["Vector"])
        ramp = node(nt, "ShaderNodeValToRGB", (-300, 0))
        ramp.color_ramp.elements[0].color = (0.42, 0.27, 0.14, 1)
        ramp.color_ramp.elements[1].color = (0.62, 0.45, 0.27, 1)
        nt.links.new(wave.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    return m


# ----------------------------------------------------------------- props
def add_rope():
    cu = bpy.data.curves.new("Line", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = 0.0024
    cu.bevel_resolution = 4
    sp = cu.splines.new("POLY")
    n = 61
    sp.points.add(n - 1)
    for i in range(n):
        x = -4.0 + 8.0 * i / (n - 1)
        sp.points[i].co = (x, 0.0, LINE_Z + 0.0075 * x * x, 1.0)
    ob = bpy.data.objects.new("Line", cu)
    bpy.context.scene.collection.objects.link(ob)
    ob.data.materials.append(simple_mat("Rope", (0.55, 0.52, 0.46), 0.9))
    return ob


def rounded_box(name, size, loc, mat, bevel=0.0012):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    ob = bpy.context.active_object
    ob.name = name
    ob.scale = size
    bpy.ops.object.transform_apply(scale=True)
    bv = ob.modifiers.new("Bevel", "BEVEL")
    bv.width = bevel
    bv.segments = 3
    ob.data.materials.append(mat)
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def add_clothespins():
    wood = simple_mat("Wood", (0.55, 0.38, 0.22), 0.55, wood=True)
    steel = simple_mat("Steel", (0.62, 0.62, 0.64), 0.32, metallic=1.0)
    for sx in (-PIN_X, PIN_X):
        zl = LINE_Z + 0.0075 * sx * sx
        top, bot = zl + 0.024, zl - 0.048
        zc, hz = (top + bot) / 2, top - bot
        for sy in (-1, 1):
            rounded_box(f"Pin_{'L' if sx < 0 else 'R'}_{sy}", (0.0105, 0.0048, hz),
                        (sx, sy * 0.0052, zc), wood)
        bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.0042, depth=0.0115,
                                            location=(sx, 0.0, zl + 0.006),
                                            rotation=(0.0, math.pi / 2, 0.0))
        sp = bpy.context.active_object
        sp.name = f"Spring_{'L' if sx < 0 else 'R'}"
        sp.data.materials.append(steel)
        for p in sp.data.polygons:
            p.use_smooth = True


# ----------------------------------------------------------------- wind
def add_wind():
    bpy.ops.object.effector_add(type="WIND", location=(1.2, -1.2, 0.5))
    w = bpy.context.active_object
    w.name = "Wind"
    f = w.field
    f.shape = "PLANE"
    f.flow = 0.6          # Kraft relativ zur Stoffgeschwindigkeit -> weich statt flatternd
    f.noise = 0.0
    f.seed = 7
    w.rotation_mode = "QUATERNION"
    base_dir = Vector((-0.30, 0.92, 0.12)).normalized()

    def gust(t):
        # langsame Boeen: Summe weicher Sinus + geglaettetes Rauschen, Werte ~0.3..1.3
        g = 0.75 + 0.28 * math.sin(2 * math.pi * t / 5.7 + 0.4) \
            + 0.16 * math.sin(2 * math.pi * t / 2.3 + 1.7) \
            + 0.22 * noise.noise(Vector((t * 0.45, 3.1, 0.7)))
        return max(0.25, g)

    for fr in range(1, F_END + 1):
        t = fr / FPS
        ramp = smoothstep(1, 40, fr)
        f.strength = WIND_STRENGTH * ramp * gust(t)
        f.keyframe_insert("strength", frame=fr)
        if fr % 5 == 1:
            yaw = math.radians(9) * math.sin(2 * math.pi * t / 7.3) + math.radians(5) * noise.noise(Vector((t * 0.3, 9.0, 1.0)))
            dir_ = Vector((base_dir.x * math.cos(yaw) - base_dir.y * math.sin(yaw),
                           base_dir.x * math.sin(yaw) + base_dir.y * math.cos(yaw), base_dir.z))
            w.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(dir_)
            w.keyframe_insert("rotation_quaternion", frame=fr)
    return w


WIND_STRENGTH = float(os.environ.get("SHIRT_WIND", "120"))


# ----------------------------------------------------------------- world, light, camera
def ensure_hdri():
    if os.path.exists(HDRI_PATH):
        return
    os.makedirs(os.path.dirname(HDRI_PATH), exist_ok=True)
    with urllib.request.urlopen(f"https://api.polyhaven.com/files/{HDRI_ID}") as r:
        url = json.load(r)["hdri"]["4k"]["hdr"]["url"]
    print("[hdri] lade", url)
    urllib.request.urlretrieve(url, HDRI_PATH)


def setup_world():
    ensure_hdri()
    w = bpy.data.worlds.new("World")
    bpy.context.scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    tc = node(nt, "ShaderNodeTexCoord", (-900, 0))
    mp = node(nt, "ShaderNodeMapping", (-700, 0))
    # Blickrichtung +Y (Azimut 90 Grad) soll auf HDRI_VIEW_U fallen
    view_az = (0.5 - HDRI_VIEW_U) * 360.0
    rot = math.radians(view_az - 90.0)
    mp.inputs["Rotation"].default_value = (0.0, 0.0, rot)
    env = node(nt, "ShaderNodeTexEnvironment", (-450, 0))
    env.image = bpy.data.images.load(HDRI_PATH)
    bg = node(nt, "ShaderNodeBackground", (-150, 0))
    bg.inputs["Strength"].default_value = 0.9
    out = node(nt, "ShaderNodeOutputWorld", (100, 0))
    nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    # Welt-Azimut der HDRI-Sonne (fuer die Sonnenlampe)
    sun_tex_az = (0.5 - HDRI_SUN_U) * 360.0
    return math.radians(sun_tex_az) - rot


def setup_sun(sun_az):
    elev = math.radians(SUN_ELEV)
    d = Vector((math.cos(sun_az) * math.cos(elev), math.sin(sun_az) * math.cos(elev), math.sin(elev)))
    ld = bpy.data.lights.new("Sun", "SUN")
    ld.energy = 4.5
    ld.color = (1.0, 0.64, 0.38)
    ld.angle = math.radians(5.0)        # weiche Schatten
    ob = bpy.data.objects.new("Sun", ld)
    bpy.context.scene.collection.objects.link(ob)
    ob.rotation_mode = "QUATERNION"
    ob.rotation_quaternion = Vector((0, 0, -1)).rotation_difference(-d)
    print(f"[sun] Azimut {math.degrees(sun_az):.1f} Grad, Richtung {tuple(round(c, 3) for c in d)}")


def setup_camera():
    scn = bpy.context.scene
    target = bpy.data.objects.new("CamTarget", None)
    target.location = (0.0, -0.015, 0.40)
    scn.collection.objects.link(target)
    cd = bpy.data.cameras.new("Cam")
    cd.lens = 50
    cd.sensor_fit = "AUTO"
    cd.sensor_width = 36
    cd.dof.use_dof = True
    cd.dof.focus_object = target
    cd.dof.aperture_fstop = 2.8
    cd.dof.aperture_blades = 7
    cam = bpy.data.objects.new("Camera", cd)
    scn.collection.objects.link(cam)
    scn.camera = cam
    con = cam.constraints.new("TRACK_TO")
    con.target = target
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    # langsamer Dolly-in
    for fr, dist in ((F_START, 2.30), (F_END, 1.86)):
        cam.location = (0.03, -dist, 0.30)
        cam.keyframe_insert("location", frame=fr)
    for fc in cam.animation_data.action.fcurves if hasattr(cam.animation_data.action, "fcurves") else []:
        for kp in fc.keyframe_points:
            kp.interpolation = "SINE"
            kp.easing = "EASE_IN_OUT"
    return cam


# ----------------------------------------------------------------- build / render
def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scn = bpy.context.scene
    scn.render.fps = FPS
    scn.frame_start, scn.frame_end = F_START, F_END
    scn.render.resolution_x, scn.render.resolution_y = 1080, 1350
    scn.unit_settings.system = "METRIC"

    shirt = build_shirt_mesh()
    for m in make_shirt_materials():
        shirt.data.materials.append(m)
    setup_cloth(shirt)
    add_rope()
    add_clothespins()
    add_wind()
    setup_world()
    setup_sun(math.radians(90.0 - SUN_FROM_VIEW))
    setup_camera()

    os.makedirs(WORK, exist_ok=True)
    path = os.path.join(WORK, "shirt.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)

    # Simulation backen (Frame 1..F_END)
    t0 = time.time()
    scn.frame_start = 1
    with bpy.context.temp_override(scene=scn, active_object=shirt, object=shirt):
        bpy.ops.ptcache.bake_all(bake=True)
    scn.frame_start = F_START
    print(f"[bake] fertig in {time.time() - t0:.0f} s")
    bpy.ops.wm.save_as_mainfile(filepath=path)


def color_management(scn):
    vs = scn.view_settings
    vs.view_transform = "AgX"
    for look in ("AgX - Medium High Contrast", "Medium High Contrast"):
        try:
            vs.look = look
            break
        except TypeError:
            pass
    vs.exposure = 0.0


def render(args):
    scn = bpy.context.scene
    r = scn.render
    r.resolution_percentage = args.pct
    color_management(scn)
    if args.engine == "cycles":
        r.engine = "CYCLES"
        c = scn.cycles
        c.device = "CPU"
        c.samples = args.samples
        c.use_adaptive_sampling = True
        c.adaptive_threshold = 0.015
        c.use_denoising = True
        c.denoiser = "OPENIMAGEDENOISE"
        c.max_bounces = 8
        c.diffuse_bounces = 3
        c.glossy_bounces = 3
        c.transmission_bounces = 4
        c.caustics_reflective = False
        c.caustics_refractive = False
        c.blur_glossy = 1.0
        r.use_motion_blur = args.tag == "final"
        r.motion_blur_shutter = 0.5
    else:
        eng = "BLENDER_EEVEE" if "BLENDER_EEVEE" in {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items} else "BLENDER_EEVEE_NEXT"
        r.engine = eng
        e = scn.eevee
        e.taa_render_samples = args.samples
        for attr, val in (("use_raytracing", True), ("use_shadows", True), ("use_gtao", True)):
            if hasattr(e, attr):
                setattr(e, attr, val)
        r.use_motion_blur = False

    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.film_transparent = False

    if args.frame:
        os.makedirs(os.path.join(OUT, args.tag), exist_ok=True)
        scn.frame_set(args.frame)
        r.filepath = os.path.join(OUT, args.tag, f"{args.tag}_f{args.frame:04d}.png")
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        print(f"[render] Frame {args.frame} in {time.time() - t0:.1f} s -> {r.filepath}")
        return

    frames_dir = os.path.join(WORK, f"frames_{args.tag}")
    os.makedirs(frames_dir, exist_ok=True)
    r.filepath = os.path.join(frames_dir, "f_")
    r.use_overwrite = args.overwrite
    r.use_placeholder = True
    if args.start:
        scn.frame_start = args.start
    if args.end:
        scn.frame_end = args.end
    t0 = time.time()
    bpy.ops.render.render(animation=True)
    print(f"[render] Animation in {time.time() - t0:.0f} s")
    if not args.no_encode:
        encode(frames_dir, args.tag)


def encode(frames_dir, tag):
    out = os.path.join(OUT, f"vvs-club-shirt_{tag}.mp4")
    even = "scale=trunc(iw/2)*2:trunc(ih/2)*2"          # H.264/yuv420p braucht gerade Masse
    vf = f"{even},noise=c0s=6:c0f=t+u,format=yuv420p" if tag != "preview" else f"{even},format=yuv420p"
    cmd = ["ffmpeg", "-y", "-framerate", str(FPS), "-start_number", str(F_START),
           "-i", os.path.join(frames_dir, "f_%04d.png"),
           "-frames:v", str(F_END - F_START + 1), "-vf", vf,
           "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-profile:v", "high",
           "-movflags", "+faststart", "-r", str(FPS), out]
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)
    print("[encode]", out)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["build", "render", "encode"])
    ap.add_argument("--engine", default="cycles", choices=["cycles", "eevee"])
    ap.add_argument("--frame", type=int, default=0)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--end", type=int, default=0)
    ap.add_argument("--pct", type=int, default=100)
    ap.add_argument("--samples", type=int, default=128)
    ap.add_argument("--tag", default="test")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--no-encode", action="store_true")
    a = ap.parse_args(argv)
    if a.stage == "build":
        build()
    elif a.stage == "render":
        render(a)
    else:
        encode(os.path.join(WORK, f"frames_{a.tag}"), a.tag)


main()
