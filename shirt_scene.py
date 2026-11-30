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
sys.stdout.reconfigure(line_buffering=True)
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
H = 0.0065                       # Kantenlaenge Simulationsnetz (feiner -> mehr Faltenwurf)
HALF_W = 0.30                    # Brustbreite 60 cm (oversized)
HPS = (0.10, 0.762)              # hoechster Schulterpunkt
SHOULDER = (0.33, 0.750)         # tiefe Schulternaht (drop shoulder)
NECK_CENTER_Z = 0.744
ARMPIT = (0.30, 0.505)
SLEEVE_ANGLE = math.radians(-40)
SLEEVE_TOP_LEN = 0.23
CUFF_W = 0.18
BULGE = 0.012                    # Abstand Vorder-/Rueckenteil in der Mitte

JERSEY_DIR = os.path.join(ROOT, "assets", "textures", "cotton_jersey")  # Poly Haven, CC0
JERSEY_TILE = 0.2636             # Kantenlaenge des Scans in Metern
BAND_W = 0.022                   # umgenaehter Saum / Bündchen / Kragenrippe
PRINT_W = 0.40                   # Druckbreite 40 cm
PRINT_TOP_BELOW_NECK = 0.135

PIN_X = 0.25                     # Klammerposition im Schnitt (Ruheform)
PIN_PULL = 0.024                 # Klammern sitzen naeher zusammen -> Stoff haengt durch, Zugfalten
PIN_X_HANG = PIN_X - PIN_PULL
LINE_Z = 0.7575
WATER_Z = -2.4                   # Meeresspiegel (Terrasse/Steg ueber dem Wasser)

# HDRI: Sonne liegt bei u=0.60, v=0.52 (3 Grad ueber Horizont).
# Kamera schaut auf u=0.47, die HDRI-Sonne steht 25 Grad rechts davon knapp ausserhalb des Bildes (Gegenlicht, Glitzern).
# Die Sonnenlampe sitzt genau dort: Gegenlicht von der Seite, Kanten leuchten, Falten bekommen Relief.
SUN_FROM_VIEW = 95.0            # Streiflicht von rechts, knapp vor der Shirtebene
SUN_ELEV = 7.0
HDRI_SUN_U = 0.60
HDRI_VIEW_U = 0.47              # Blick Richtung Sonnenseite: goldener Himmel hinter dem Shirt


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
        ("open", [(-HALF_W, 0.0), (HALF_W, 0.0)], "hem"),          # Saum
        ("seam", [(HALF_W, 0.0), ARMPIT], "side"),                  # Seitennaht
        ("seam", [ARMPIT, c2], "sleeve"),                           # Aermel unten
        ("open", [c2, c1], "cuff"),                                 # Aermelbuendchen
        ("seam", [c1, SHOULDER], "sleeve"),                         # Aermel oben
        ("seam", [SHOULDER, HPS], "shoulder"),                      # Schulter
        ("open", neck(HPS[0], -HPS[0]), "neck"),                    # Halsausschnitt
        ("seam", mirror([HPS, SHOULDER]), "shoulder"),
        ("seam", mirror([SHOULDER, c1]), "sleeve"),
        ("open", mirror([c1, c2]), "cuff"),
        ("seam", mirror([c2, ARMPIT]), "sleeve"),
        ("seam", mirror([ARMPIT, (HALF_W, 0.0)]), "side"),
    ]
    return segs


def resample(segs, h):
    """Konturpunkte im Abstand ~h. Liefert Punkte, Flag 'liegt auf Naht', Naht-Strecken."""
    pts, on_seam = [], []
    seam_lines = []
    for kind, poly, _name in segs:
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
    for kind, poly, _name in segs:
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

    open_lines = {"neck": [], "edge": []}
    for kind, pl, name in segs:
        if kind == "open":
            ls = [(pl[i], pl[i + 1]) for i in range(len(pl) - 1)]
            open_lines["edge"] += ls
            if name == "neck":
                open_lines["neck"] += ls

    def crease(x, z):
        """Faltkanten vom Zusammenlegen (Ruheform -> der Stoff 'erinnert' sich)."""
        a = 0.005
        c = a * math.exp(-((abs(x) - 0.165) / 0.008) ** 2) * (1.0 if z < 0.70 else 0.0)
        c -= 0.8 * a * math.exp(-((z - 0.37) / 0.008) ** 2) * (1.0 if abs(x) < 0.30 else 0.0)
        c += 0.6 * a * math.exp(-((z - 0.56) / 0.007) ** 2) * (1.0 if abs(x) > 0.20 else 0.0)  # Aermel eingeschlagen
        return c

    bm = bmesh.new()
    back, front = [], []
    attrs = []        # je erzeugtem Vertex: (d_seam, d_edge, d_neck)
    for i, v in enumerate(out_v):
        p = (v.x, v.y)
        shared = bidx[i] is not None and on_seam[bidx[i]]
        ds = seam_dist(p)
        de = min(seg_dist(p, a, b) for a, b in open_lines["edge"])
        dn = min(seg_dist(p, a, b) for a, b in open_lines["neck"])
        f = 0.0 if shared else smoothstep(0.0, 0.06, ds)
        cr = crease(*p)
        vb = bm.verts.new((p[0], -BULGE * f + cr, p[1]))
        back.append(vb)
        attrs.append((ds, de, dn))
        if shared:
            front.append(vb)
        else:
            front.append(bm.verts.new((p[0], BULGE * f + cr, p[1])))
            attrs.append((ds, de, dn))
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
            loop[uv_fab].uv = (co.x / JERSEY_TILE, co.z / JERSEY_TILE)

    me = bpy.data.meshes.new("Shirt")
    bm.to_mesh(me)
    bm.free()
    me.uv_layers["Print"].active_render = True
    # Ruheform-Abstaende fuer Shader (Naehte, Saum, Kragenrippe); Cloth verformt nur, Attribute bleiben
    for k, name in enumerate(("d_seam", "d_edge", "d_neck")):
        at = me.attributes.new(name, "FLOAT", "POINT")
        at.data.foreach_set("value", [a[k] for a in attrs])
    for poly_ in me.polygons:
        poly_.use_smooth = True

    ob = bpy.data.objects.new("Shirt", me)
    bpy.context.scene.collection.objects.link(ob)

    # Pin-Gruppe: Stoff unter den beiden Klammern
    vg = ob.vertex_groups.new(name="pin")
    side_groups = {-1: ob.vertex_groups.new(name="pinL"), 1: ob.vertex_groups.new(name="pinR")}
    for v in me.vertices:
        x, z = v.co.x, v.co.z
        for sgn in (-1, 1):
            dx = abs(x - sgn * PIN_X)
            if dx < 0.012 and z > z_top_at(x) - 0.030:
                vg.add([v.index], 1.0, "REPLACE")
                side_groups[sgn].add([v.index], 1.0, "REPLACE")
    # Umgenaehte Kanten: doppelter Stoff -> steifer und dicker
    band = ob.vertex_groups.new(name="band")
    d_edge = me.attributes["d_edge"].data
    for v in me.vertices:
        w = 1.0 - smoothstep(BAND_W * 0.8, BAND_W * 1.25, d_edge[v.index].value)
        if w > 0:
            band.add([v.index], w, "REPLACE")
    print(f"[shirt] {len(me.vertices)} Vertices, {len(me.polygons)} Faces, "
          f"pinned {sum(1 for v in me.vertices if any(g.group == vg.index for g in v.groups))}")
    return ob


_print_aspect = None


def PRINT_ASPECT_HW():
    global _print_aspect
    if _print_aspect is None:
        img = bpy.data.images.load(PRINT_PNG, check_existing=True)
        _print_aspect = img.size[1] / img.size[0]
    return _print_aspect


def add_pin_hooks(ob):
    """Klammern ziehen den Stoff waehrend des Vorlaufs zusammen: Durchhang zwischen den Klammern."""
    for sgn, side in ((-1, "L"), (1, "R")):
        z0 = z_top_at(PIN_X) - 0.012
        e = bpy.data.objects.new(f"PinHook_{side}", None)
        bpy.context.scene.collection.objects.link(e)
        e.location = (sgn * PIN_X, 0.0, z0)
        bpy.context.view_layer.update()
        h = ob.modifiers.new(f"Hook_{side}", "HOOK")
        h.object = e
        h.vertex_group = f"pin{side}"
        h.center = e.location
        h.matrix_inverse = e.matrix_world.inverted()
        for fr, x in ((3, PIN_X), (38, PIN_X_HANG)):
            e.location = (sgn * x, 0.0, z0)
            e.keyframe_insert("location", frame=fr)   # Bezier: weich an- und auslaufend


def setup_cloth(ob):
    add_pin_hooks(ob)
    m = ob.modifiers.new("Cloth", "CLOTH")
    s = m.settings
    s.quality = 10
    s.mass = 0.55                  # schwere Baumwolle (~240 g/m2)
    s.air_damping = 2.0            # ruhiger, weniger Flattern
    s.tension_stiffness = 30
    s.compression_stiffness = 30
    s.shear_stiffness = 12
    s.bending_stiffness = 0.9      # feineres Netz: weicher Fall, mehr Falten
    s.vertex_group_bending = "band"
    s.bending_stiffness_max = 6.0
    s.tension_damping = 8
    s.compression_damping = 8
    s.shear_damping = 8
    s.bending_damping = 1.0
    s.vertex_group_mass = "pin"
    s.pin_stiffness = 1.0
    c = m.collision_settings
    c.use_collision = False
    c.use_self_collision = True
    c.self_distance_min = 0.003
    c.self_friction = 5
    c.collision_quality = 3
    pc = m.point_cache
    pc.frame_start = 1
    pc.frame_end = F_END
    pc.use_disk_cache = True

    sub = ob.modifiers.new("Subsurf", "SUBSURF")
    sub.levels = 1
    sub.render_levels = 2
    sub.use_limit_surface = False   # Limit-Surface kostet hier ~6 GB RAM, optisch kein Unterschied
    sol = ob.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = 0.0034
    sol.vertex_group = "band"
    sol.thickness_vertex_group = 0.53   # ausserhalb der Kanten 1.8 mm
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


def math_node(nt, op, a, b=None, loc=(0, 0), clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.location = loc
    n.use_clamp = clamp
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            nt.links.new(v, n.inputs[i])
    return n.outputs[0]


def smooth_range(nt, src, f0, f1, t0, t1, loc=(0, 0)):
    n = nt.nodes.new("ShaderNodeMapRange")
    n.location = loc
    n.interpolation_type = "SMOOTHSTEP"
    n.clamp = True
    nt.links.new(src, n.inputs["Value"])
    n.inputs["From Min"].default_value = f0
    n.inputs["From Max"].default_value = f1
    n.inputs["To Min"].default_value = t0
    n.inputs["To Max"].default_value = t1
    return n.outputs["Result"]


def attr(nt, name, loc):
    n = nt.nodes.new("ShaderNodeAttribute")
    n.attribute_type = "GEOMETRY"
    n.attribute_name = name
    n.location = loc
    return n.outputs["Fac"]


def jersey_image(nt, kind, loc, uv, non_color=True):
    t = nt.nodes.new("ShaderNodeTexImage")
    t.location = loc
    t.image = bpy.data.images.load(os.path.join(JERSEY_DIR, f"cotton_jersey_{kind}_2k.png"), check_existing=True)
    if non_color:
        t.image.colorspace_settings.name = "Non-Color"
    nt.links.new(uv, t.inputs["Vector"])
    return t


def fabric_height(nt):
    """Hoehenfeld aus Ruheform-Abstaenden: Steppnaehte, Saumkante, Naehte, Kragenrippe."""
    d_seam = attr(nt, "d_seam", (-1600, -900))
    d_edge = attr(nt, "d_edge", (-1600, -1050))
    d_neck = attr(nt, "d_neck", (-1600, -1200))

    def groove(d, c, w, y):
        dd = math_node(nt, "ABSOLUTE", math_node(nt, "SUBTRACT", d, c, (-1400, y)), None, (-1250, y))
        return smooth_range(nt, dd, 0.0, w, 1.0, 0.0, (-1100, y))

    g1 = groove(d_edge, BAND_W - 0.003, 0.0012, -1000)          # Doppelnadel-Steppnaht
    g2 = groove(d_edge, BAND_W + 0.0034, 0.0012, -1100)
    band = smooth_range(nt, d_edge, BAND_W * 0.9, BAND_W * 1.05, 1.0, 0.0, (-1100, -1250))
    ridge = smooth_range(nt, d_seam, 0.0, 0.007, 1.0, 0.0, (-1100, -1400))
    seam_line = smooth_range(nt, d_seam, 0.0, 0.0009, 1.0, 0.0, (-1100, -1550))
    neck_band = smooth_range(nt, d_neck, 0.0165, 0.0185, 1.0, 0.0, (-1100, -1700))
    uv = nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = "Fabric"
    uv.location = (-1600, -1800)
    rib = nt.nodes.new("ShaderNodeTexWave")
    rib.location = (-1350, -1800)
    rib.wave_type = "BANDS"
    rib.bands_direction = "X"
    rib.inputs["Scale"].default_value = 83.0    # ~2 mm Rippen (1x1-Rib)
    nt.links.new(uv.outputs["UV"], rib.inputs["Vector"])
    h = math_node(nt, "MULTIPLY", band, 0.35, (-900, -1250))
    h = math_node(nt, "ADD", h, math_node(nt, "MULTIPLY", ridge, 0.6, (-900, -1400)), (-800, -1300))
    h = math_node(nt, "SUBTRACT", h, math_node(nt, "MULTIPLY", math_node(nt, "ADD", g1, g2, (-950, -1050)), 1.0, (-900, -1050)), (-700, -1200))
    h = math_node(nt, "SUBTRACT", h, math_node(nt, "MULTIPLY", seam_line, 0.8, (-900, -1550)), (-600, -1300))
    rib_h = math_node(nt, "MULTIPLY", math_node(nt, "MULTIPLY", rib.outputs["Fac"], neck_band, (-1000, -1750)), 0.5, (-900, -1750))
    h = math_node(nt, "ADD", h, rib_h, (-500, -1400))
    # leichte Unebenheit im Zentimeterbereich + feine Faserunruhe -> nicht glattgebuegelt
    lump = nt.nodes.new("ShaderNodeTexNoise")
    lump.location = (-1350, -2050)
    lump.inputs["Scale"].default_value = 11.0      # ~2-3 cm
    lump.inputs["Detail"].default_value = 6.0
    lump.inputs["Roughness"].default_value = 0.6
    nt.links.new(uv.outputs["UV"], lump.inputs["Vector"])
    fuzz = nt.nodes.new("ShaderNodeTexNoise")
    fuzz.location = (-1350, -2300)
    fuzz.inputs["Scale"].default_value = 260.0     # ~1 mm
    fuzz.inputs["Detail"].default_value = 2.0
    nt.links.new(uv.outputs["UV"], fuzz.inputs["Vector"])
    h = math_node(nt, "ADD", h, math_node(nt, "MULTIPLY", lump.outputs["Fac"], 0.9, (-900, -2050)), (-400, -1500))
    return math_node(nt, "ADD", h, math_node(nt, "MULTIPLY", fuzz.outputs["Fac"], 0.25, (-900, -2300)), (-300, -1600))


def make_shirt_materials():
    # 0: Ruecken mit Druck, 1: Vorderteil, 2: Innenseite/Kanten
    mats = []
    for name, with_print in (("Shirt_Back", True), ("Shirt_Front", False), ("Shirt_Inner", False)):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        outn = node(nt, "ShaderNodeOutputMaterial", (900, 0))
        uvf = node(nt, "ShaderNodeUVMap", (-1600, 0), uv_map="Fabric")
        t_nor = jersey_image(nt, "nor_gl", (-1300, -200), uvf.outputs["UV"])
        t_rough = jersey_image(nt, "rough", (-1300, -500), uvf.outputs["UV"])
        t_diff = jersey_image(nt, "diff", (-1300, 300), uvf.outputs["UV"], non_color=False)
        nmap = node(nt, "ShaderNodeNormalMap", (-900, -200), uv_map="Fabric")
        nmap.inputs["Strength"].default_value = 1.0
        nt.links.new(t_nor.outputs["Color"], nmap.inputs["Color"])
        height = fabric_height(nt)
        bump = node(nt, "ShaderNodeBump", (-300, -400))
        bump.inputs["Strength"].default_value = 1.0
        bump.inputs["Distance"].default_value = 0.0007
        nt.links.new(height, bump.inputs["Height"])
        nt.links.new(nmap.outputs["Normal"], bump.inputs["Normal"])

        base = node(nt, "ShaderNodeBsdfPrincipled", (100, 200))
        set_in(base, "Sheen Weight", 0.7)          # samtiger Faserschimmer an flachen Winkeln
        set_in(base, "Sheen Roughness", 0.55)
        set_in(base, "Sheen Tint", (0.45, 0.45, 0.48, 1.0))
        set_in(base, "Specular IOR Level", 0.12)   # Baumwolle streut, kaum Spiegelung
        # tiefes, neutrales Schwarz mit der Garnstruktur des Scans
        bw = node(nt, "ShaderNodeRGBToBW", (-1000, 300))
        nt.links.new(t_diff.outputs["Color"], bw.inputs["Color"])
        lum = smooth_range(nt, bw.outputs["Val"], 0.35, 0.75, 0.009, 0.018, (-800, 300))
        # leicht fleckige Faerbung wie bei gefaerbter Baumwolle
        mott = node(nt, "ShaderNodeTexNoise", (-1000, 450))
        mott.inputs["Scale"].default_value = 2.5
        mott.inputs["Detail"].default_value = 4.0
        nt.links.new(uvf.outputs["UV"], mott.inputs["Vector"])
        mfac = smooth_range(nt, mott.outputs["Fac"], 0.3, 0.7, 0.88, 1.12, (-800, 450))
        lum = math_node(nt, "MULTIPLY", lum, mfac, (-700, 380))
        comb = node(nt, "ShaderNodeCombineColor", (-600, 300))
        for ch in ("Red", "Green", "Blue"):
            nt.links.new(lum, comb.inputs[ch])
        nt.links.new(comb.outputs["Color"], base.inputs["Base Color"])
        rough = smooth_range(nt, t_rough.outputs["Color"], 0.5, 1.0, 0.86, 1.0, (-800, -500))
        nt.links.new(rough, base.inputs["Roughness"])
        nt.links.new(bump.outputs["Normal"], base.inputs["Normal"])
        if not with_print:
            nt.links.new(base.outputs["BSDF"], outn.inputs["Surface"])
        else:
            uvp = node(nt, "ShaderNodeUVMap", (-1600, 800), uv_map="Print")
            tex = node(nt, "ShaderNodeTexImage", (-1300, 800), extension="CLIP", interpolation="Cubic")
            tex.image = bpy.data.images.load(PRINT_PNG, check_existing=True)
            tex.image.alpha_mode = "STRAIGHT"
            nt.links.new(uvp.outputs["UV"], tex.inputs["Vector"])
            # Druckfarbe: Plastisol, fuellt das Gewebe teilweise, leicht erhaben
            nweak = node(nt, "ShaderNodeNormalMap", (-900, 600), uv_map="Fabric")
            nweak.inputs["Strength"].default_value = 0.7
            nt.links.new(t_nor.outputs["Color"], nweak.inputs["Color"])
            ink_h = math_node(nt, "ADD", height, math_node(nt, "MULTIPLY", tex.outputs["Alpha"], 0.2, (-700, 700)), (-500, 700))
            ibump = node(nt, "ShaderNodeBump", (-300, 700))
            ibump.inputs["Distance"].default_value = 0.0003
            nt.links.new(ink_h, ibump.inputs["Height"])
            nt.links.new(nweak.outputs["Normal"], ibump.inputs["Normal"])
            ink = node(nt, "ShaderNodeBsdfPrincipled", (100, 800))
            set_in(ink, "Roughness", 0.88)
            set_in(ink, "Specular IOR Level", 0.15)
            set_in(ink, "Sheen Weight", 0.4)
            cc = node(nt, "ShaderNodeMix", (-200, 900), data_type="RGBA", blend_type="MULTIPLY")
            cc.inputs["Factor"].default_value = 1.0
            nt.links.new(tex.outputs["Color"], cc.inputs["A"])
            nt.links.new(t_diff.outputs["Color"], cc.inputs["B"])
            ink_col = smooth_range(nt, cc.outputs["Result"], 0.0, 1.0, 0.0, 1.05, (-50, 900))
            nt.links.new(ink_col, ink.inputs["Base Color"])
            nt.links.new(ibump.outputs["Normal"], ink.inputs["Normal"])
            mixs = node(nt, "ShaderNodeMixShader", (600, 300))
            # Deckkraft folgt der Maschenstruktur: Druck sitzt im Stoff, nicht als Folie darauf
            cover = smooth_range(nt, bw.outputs["Val"], 0.35, 0.75, 0.72, 1.0, (300, 500))
            # Siebdruck: feine Risse in der Farbschicht, nur stellenweise (vom Tragen/Waschen)
            vor = node(nt, "ShaderNodeTexVoronoi", (-1000, 1150), feature="DISTANCE_TO_EDGE")
            vor.inputs["Scale"].default_value = 34.0           # Zellen ~8 mm
            set_in(vor, "Randomness", 0.9)
            nt.links.new(uvf.outputs["UV"], vor.inputs["Vector"])
            crack = smooth_range(nt, vor.outputs["Distance"], 0.0, 0.045, 1.0, 0.0, (-800, 1150))
            patch_n = node(nt, "ShaderNodeTexNoise", (-1000, 1350))
            patch_n.inputs["Scale"].default_value = 3.0
            patch_n.inputs["Detail"].default_value = 3.0
            nt.links.new(uvf.outputs["UV"], patch_n.inputs["Vector"])
            patch = smooth_range(nt, patch_n.outputs["Fac"], 0.48, 0.66, 0.0, 0.8, (-800, 1350))
            keep = math_node(nt, "SUBTRACT", 1.0, math_node(nt, "MULTIPLY", crack, patch, (-600, 1250)), (-450, 1250))
            # Farbschicht unterschiedlich dick -> Deckkraft schwankt leicht
            thick_n = node(nt, "ShaderNodeTexNoise", (-1000, 1550))
            thick_n.inputs["Scale"].default_value = 18.0
            nt.links.new(uvf.outputs["UV"], thick_n.inputs["Vector"])
            thick = smooth_range(nt, thick_n.outputs["Fac"], 0.3, 0.7, 0.86, 1.0, (-800, 1550))
            cov = math_node(nt, "MULTIPLY", cover, math_node(nt, "MULTIPLY", keep, thick, (-300, 1300)), (400, 600))
            nt.links.new(math_node(nt, "MULTIPLY", tex.outputs["Alpha"], cov, (450, 450)), mixs.inputs["Fac"])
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
def line_z(x):
    return LINE_Z + 0.0075 * x * x


def add_rope():
    """Dreischaeftig gedrehtes Baumwollseil, ~5 mm."""
    cu = bpy.data.curves.new("Line", "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = 0.00135
    cu.bevel_resolution = 3
    r_helix, pitch, x0, x1 = 0.00118, 0.0105, -4.0, 4.0
    steps_per_turn = 10
    n = int((x1 - x0) / pitch * steps_per_turn)
    for k in range(3):
        sp = cu.splines.new("POLY")
        sp.points.add(n - 1)
        for i in range(n):
            x = x0 + (x1 - x0) * i / (n - 1)
            a = 2 * math.pi * (x - x0) / pitch + k * 2 * math.pi / 3
            sp.points[i].co = (x, r_helix * math.cos(a), line_z(x) + r_helix * math.sin(a), 1.0)
    ob = bpy.data.objects.new("Line", cu)
    bpy.context.scene.collection.objects.link(ob)
    m = simple_mat("Rope", (0.62, 0.58, 0.50), 0.92)
    set_in(m.node_tree.nodes["Principled BSDF"], "Sheen Weight", 0.5)
    ob.data.materials.append(m)
    return ob


def rounded_box(name, size, loc, mat, bevel=0.0012):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    ob = bpy.context.active_object
    ob.name = name
    ob.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bv = ob.modifiers.new("Bevel", "BEVEL")
    bv.width = bevel
    bv.segments = 3
    ob.data.materials.append(mat)
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def add_coil(name, center, mat, radius=0.0036, wire=0.00055, length=0.0118, turns=5.5):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = wire
    cu.bevel_resolution = 3
    sp = cu.splines.new("POLY")
    n = int(turns * 24)
    sp.points.add(n - 1)
    cx, cy, cz = center
    for i in range(n):
        t = i / (n - 1)
        a = 2 * math.pi * turns * t
        sp.points[i].co = (cx - length / 2 + length * t, cy + radius * math.cos(a), cz + radius * math.sin(a), 1.0)
    ob = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(ob)
    ob.data.materials.append(mat)
    return ob


def add_clothespins():
    wood = simple_mat("Wood", (0.55, 0.38, 0.22), 0.55, wood=True)
    steel = simple_mat("Steel", (0.62, 0.62, 0.64), 0.32, metallic=1.0)
    for sx in (-PIN_X_HANG, PIN_X_HANG):
        side = "L" if sx < 0 else "R"
        zl = line_z(sx)
        top, bot = zl + 0.024, zl - 0.048
        zc, hz = (top + bot) / 2, top - bot
        for sy in (-1, 1):
            ob = rounded_box(f"Pin_{side}_{sy}", (0.0105, 0.0060, hz), (sx, sy * 0.0058, zc), wood)
            # Backe verjuengt sich zum Greifende, Griffende leicht gespreizt
            tp = ob.modifiers.new("Taper", "SIMPLE_DEFORM")
            tp.deform_method = "TAPER"
            tp.deform_axis = "Z"
            tp.factor = 0.35              # Backe zum Greifende verjuengt
            bpy.ops.object.modifier_move_to_index(modifier="Taper", index=0)
            ob.rotation_euler = (sy * math.radians(-1.5), 0.0, 0.0)
        add_coil(f"Spring_{side}", (sx, 0.0, zl + 0.007), steel)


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


def add_turbulence():
    """Raeumliche Unruhe im Wind; das Feld treibt mit dem Wind, damit sich das Muster bewegt."""
    bpy.ops.object.effector_add(type="TURBULENCE", location=(0.0, -0.6, 0.4))
    tb = bpy.context.active_object
    tb.name = "Turbulence"
    f = tb.field
    f.strength = WIND_STRENGTH * 0.22
    f.size = 0.35
    f.flow = 0.5
    f.noise = 0.0
    f.seed = 11
    for fr, y in ((1, -0.6), (F_END, -0.6 + 0.9 * F_END / FPS)):
        tb.location = (0.0, y, 0.4)
        tb.keyframe_insert("location", frame=fr)
    return tb


WIND_STRENGTH = float(os.environ.get("SHIRT_WIND", "120"))


# ----------------------------------------------------------------- sea
def add_sea():
    """Bewegtes Meer bis zum Horizont: Duenung + Kabbelwellen als animierte Normalen (Hintergrund ist unscharf)."""
    R = 3000.0
    me = bpy.data.meshes.new("Sea")
    me.from_pydata([(-R, 0.5, WATER_Z), (R, 0.5, WATER_Z), (R, R, WATER_Z), (-R, R, WATER_Z)], [], [(0, 1, 2, 3)])
    ob = bpy.data.objects.new("Sea", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.visible_shadow = False
    m = bpy.data.materials.new("Sea")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = node(nt, "ShaderNodeOutputMaterial", (900, 0))
    bsdf = node(nt, "ShaderNodeBsdfPrincipled", (500, 0))
    set_in(bsdf, "Base Color", (0.006, 0.020, 0.026, 1.0))
    set_in(bsdf, "Roughness", 0.06)
    set_in(bsdf, "IOR", 1.333)
    geo = node(nt, "ShaderNodeNewGeometry", (-1200, 0))

    def mapped(scale, loc):
        mp = node(nt, "ShaderNodeMapping", loc)
        mp.inputs["Scale"].default_value = scale
        nt.links.new(geo.outputs["Position"], mp.inputs["Vector"])
        return mp.outputs["Vector"]

    secs = (F_END - 1) / FPS
    # Duenung: lange Wellenkaemme parallel zum Horizont, laufen auf die Kueste zu
    swell = node(nt, "ShaderNodeTexWave", (-700, 200), wave_type="BANDS", bands_direction="Y")
    swell.inputs["Scale"].default_value = 0.09            # ~3.5 m Wellenlaenge
    set_in(swell, "Distortion", 3.0)
    set_in(swell, "Detail", 2.0)
    set_in(swell, "Detail Scale", 0.6)
    nt.links.new(mapped((0.35, 1.0, 1.0), (-950, 200)), swell.inputs["Vector"])
    # Kabbelung: 4D-Rauschen, in X gestreckt, Zeit ueber W
    chop = node(nt, "ShaderNodeTexNoise", (-700, -150), noise_dimensions="4D")
    chop.inputs["Scale"].default_value = 1.1
    chop.inputs["Detail"].default_value = 10.0
    chop.inputs["Roughness"].default_value = 0.62
    nt.links.new(mapped((0.45, 1.3, 1.0), (-950, -150)), chop.inputs["Vector"])
    fine = node(nt, "ShaderNodeTexNoise", (-700, -450), noise_dimensions="4D")
    fine.inputs["Scale"].default_value = 5.0
    fine.inputs["Detail"].default_value = 6.0
    nt.links.new(mapped((0.6, 1.4, 1.0), (-950, -450)), fine.inputs["Vector"])
    for sock, v0, v1 in ((swell.inputs["Phase Offset"], 0.0, -2 * math.pi * 0.16 * secs),
                         (chop.inputs["W"], 0.0, 0.32 * secs),
                         (fine.inputs["W"], 0.0, 0.9 * secs)):
        for fr, v in ((1, v0), (F_END, v1)):
            sock.default_value = v
            sock.keyframe_insert("default_value", frame=fr)
    h = math_node(nt, "MULTIPLY", swell.outputs["Fac"], 0.55, (-400, 200))
    h = math_node(nt, "ADD", h, math_node(nt, "MULTIPLY", chop.outputs["Fac"], 0.9, (-400, -150)), (-250, 0))
    h = math_node(nt, "ADD", h, math_node(nt, "MULTIPLY", fine.outputs["Fac"], 0.25, (-400, -450)), (-100, -100))
    bump = node(nt, "ShaderNodeBump", (200, -150))
    bump.inputs["Strength"].default_value = 1.0
    bump.inputs["Distance"].default_value = 0.12
    nt.links.new(h, bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    me.materials.append(m)
    # Wellen linear durchlaufen lassen (kein Abbremsen am Anfang/Ende)
    try:
        for fc in m.node_tree.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
    except AttributeError:
        for layer in m.node_tree.animation_data.action.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    for fc in cb.fcurves:
                        for kp in fc.keyframe_points:
                            kp.interpolation = "LINEAR"
    return ob


# ----------------------------------------------------------------- world, light, camera
def ensure_hdri():
    if os.path.exists(HDRI_PATH):
        return
    os.makedirs(os.path.dirname(HDRI_PATH), exist_ok=True)
    with urllib.request.urlopen(f"https://api.polyhaven.com/files/{HDRI_ID}") as r:
        url = json.load(r)["hdri"]["4k"]["hdr"]["url"]
    print("[hdri] lade", url)
    urllib.request.urlretrieve(url, HDRI_PATH)


def ensure_jersey():
    os.makedirs(JERSEY_DIR, exist_ok=True)
    for kind in ("diff", "nor_gl", "rough"):
        path = os.path.join(JERSEY_DIR, f"cotton_jersey_{kind}_2k.png")
        if not os.path.exists(path):
            url = f"https://dl.polyhaven.org/file/ph-assets/Textures/png/2k/cotton_jersey/cotton_jersey_{kind}_2k.png"
            print("[jersey] lade", url)
            urllib.request.urlretrieve(url, path)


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
    ld.energy = 6.5
    ld.color = (1.0, 0.72, 0.50)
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
    # langsamer Dolly-in (sanft an- und auslaufend) + minimale Unruhe eines echten Sliders
    def nz(t, seed, freq):
        return noise.noise(Vector((t * freq, seed, 0.37 * seed)))

    for fr in range(1, F_END + 1):
        t = fr / FPS
        u = min(max((fr - F_START) / (F_END - F_START), 0.0), 1.0)
        e = 0.5 - 0.5 * math.cos(math.pi * u)
        dist = 2.30 + (1.86 - 2.30) * e
        # Gimbal: langsames "Atmen" (Millimeter) plus feines Zittern
        cam.location = (0.03 + 0.0024 * nz(t, 1.0, 0.33) + 0.0004 * nz(t, 5.0, 2.1),
                        -dist + 0.0015 * nz(t, 6.0, 0.25),
                        0.30 + 0.0020 * nz(t, 2.0, 0.41) + 0.0004 * nz(t, 7.0, 2.4))
        cam.keyframe_insert("location", frame=fr)
        target.location = (0.0035 * nz(t, 3.0, 0.29), -0.015, 0.40 + 0.0030 * nz(t, 4.0, 0.37))
        target.keyframe_insert("location", frame=fr)
    return cam


# ----------------------------------------------------------------- build / render
def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scn = bpy.context.scene
    scn.render.fps = FPS
    scn.frame_start, scn.frame_end = F_START, F_END
    scn.render.resolution_x, scn.render.resolution_y = 1080, 1350
    scn.unit_settings.system = "METRIC"

    ensure_jersey()
    shirt = build_shirt_mesh()
    for m in make_shirt_materials():
        shirt.data.materials.append(m)
    setup_cloth(shirt)
    add_rope()
    add_clothespins()
    add_wind()
    add_turbulence()
    add_sea()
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
    vs.exposure = 0.15
    # Kamera-Weissabgleich auf "Schatten" (~8000 K): warmes Abendlicht wie aus einer echten Kamera
    if hasattr(vs, "use_white_balance"):
        vs.use_white_balance = True
        vs.white_balance_temperature = 8200
        vs.white_balance_tint = 6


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
        post_still(r.filepath)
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


def post_filter(grain=True):
    """Linsen-/Film-Look: Glow nur in den Lichtern, leichte Vignette, Korn auf der Luminanz."""
    even = "scale=trunc(iw/2)*2:trunc(ih/2)*2"          # H.264/yuv420p braucht gerade Masse
    # Objektiv: leichte Verzeichnung, Farbsaeume zum Rand hin (R/G/B unterschiedlich stark verzeichnet)
    lens = ("format=gbrp,split=3[lr0][lg0][lb0];"
            "[lr0]extractplanes=r,lenscorrection=k1=-0.022:i=bilinear[lr];"
            "[lg0]extractplanes=g,lenscorrection=k1=-0.026:i=bilinear[lg];"
            "[lb0]extractplanes=b,lenscorrection=k1=-0.030:i=bilinear[lb];"
            "[lg][lb][lr]mergeplanes=0x001020:gbrp")
    # Glow strikt in RGB mischen (screen auf YUV-Chroma verschiebt die Farben nach Magenta)
    glow = ("format=gbrp,split[a][b];[b]curves=all='0/0 0.62/0 1/0.85',gblur=sigma=22,format=gbrp[gl];"
            "[a][gl]blend=all_mode=screen:all_opacity=0.45,format=gbrp")
    chain = f"{even},{lens},{glow},format=yuv420p,vignette=angle=PI/5.5"
    if grain:
        chain += ",noise=c0s=5:c0f=t+u"
    return chain


def encode(frames_dir, tag):
    out = os.path.join(OUT, f"vvs-club-shirt_{tag}.mp4")
    vf = post_filter(grain=tag != "preview")
    cmd = ["ffmpeg", "-y", "-v", "error", "-framerate", str(FPS), "-start_number", str(F_START),
           "-i", os.path.join(frames_dir, "f_%04d.png"),
           "-frames:v", str(F_END - F_START + 1), "-vf", vf,
           "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-profile:v", "high",
           "-movflags", "+faststart", "-r", str(FPS), out]
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)
    print("[encode]", out)


def post_still(path):
    out = path.replace(".png", "_post.png")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", path, "-vf", post_filter(),
                    "-frames:v", "1", "-update", "1", out], check=True)
    print("[post]", out)


def export_pc2():
    """Gebackene Stoffbewegung als PC2-Vertexcache schreiben und Cloth durch Mesh-Cache ersetzen.
    Spart beim Rendern ~6 GB (Cloth-Solver und Self-Collision werden nicht mehr aufgebaut)."""
    import struct
    import numpy as np
    scn = bpy.context.scene
    sh = bpy.data.objects["Shirt"]
    keep = {m.name: (m.show_viewport, m.show_render) for m in sh.modifiers}
    for m in sh.modifiers:
        if m.type in ("SUBSURF", "SOLIDIFY"):
            m.show_viewport = False
    n = len(sh.data.vertices)
    path = os.path.join(WORK, "shirt.pc2")
    frames = range(1, F_END + 1)
    with open(path, "wb") as f:
        f.write(struct.pack("<12siiffi", b"POINTCACHE2\0", 1, n, 1.0, 1.0, len(frames)))
        for fr in frames:
            scn.frame_set(fr)
            ev = sh.evaluated_get(bpy.context.evaluated_depsgraph_get())
            me = ev.to_mesh()
            assert len(me.vertices) == n
            co = np.empty(n * 3, dtype=np.float32)
            me.vertices.foreach_get("co", co)
            ev.to_mesh_clear()
            f.write(co.tobytes())
            if fr % 50 == 0:
                print(f"[pc2] Frame {fr}")
    for m in list(sh.modifiers):
        if m.type in ("CLOTH", "HOOK"):
            sh.modifiers.remove(m)
    for name, (v, r) in keep.items():
        if name in sh.modifiers:
            sh.modifiers[name].show_viewport, sh.modifiers[name].show_render = v, r
    mc = sh.modifiers.new("ClothCache", "MESH_CACHE")
    mc.cache_format = "PC2"
    mc.filepath = path
    mc.frame_start = 1.0
    mc.interpolation = "LINEAR"
    bpy.ops.object.select_all(action="DESELECT")
    with bpy.context.temp_override(object=sh, active_object=sh):
        bpy.ops.object.modifier_move_to_index(modifier="ClothCache", index=0)
    for o in [o for o in bpy.data.objects if o.name.startswith("PinHook_")]:
        bpy.data.objects.remove(o)
    out = os.path.join(WORK, "shirt_render.blend")
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print("[pc2]", path, "->", out)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["build", "materials", "render", "encode", "pc2", "relight"])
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
    elif a.stage == "materials":
        ensure_jersey()
        sh = bpy.data.objects["Shirt"]
        old = list(sh.data.materials)
        sh.data.materials.clear()
        for m in make_shirt_materials():
            sh.data.materials.append(m)
        for m in old:
            bpy.data.materials.remove(m)
        bpy.ops.wm.save_mainfile()
        print("[materials] neu aufgebaut")
    elif a.stage == "relight":
        for name in ("Sun",):
            if name in bpy.data.objects:
                bpy.data.objects.remove(bpy.data.objects[name])
        setup_sun(math.radians(90.0 - SUN_FROM_VIEW))
        setup_world()
        bpy.ops.wm.save_mainfile()
        print("[relight] fertig")
    elif a.stage == "pc2":
        export_pc2()
    elif a.stage == "render":
        render(a)
    else:
        encode(os.path.join(WORK, f"frames_{a.tag}"), a.tag)


main()
