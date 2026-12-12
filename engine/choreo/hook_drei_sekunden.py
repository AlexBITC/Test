"""Regie fuer 'Drei Sekunden entscheiden' (folge-14-hook-drei-sekunden). Szenen-Index 0..7 = Szene 1..8.

Vorlage im v3-Format, umgesetzt auf Engine 2.5: Kalle allein im Studio, je Szene links oder rechts im Bild (Feld
kalle_pos), Kamera nach Feld kamera (harter_zoom, push_in, schwenk, rueckfahrt, zoom_gesicht). Die Bausteine (Feld
elemente) sind flache 3D-Karten aus assets/props/hook_drei_sekunden.py; die Regie setzt sie in der Schaerfeebene an
feste Bildpositionen auf der Kalle gegenueberliegenden Seite (x 120-940, y 540-1220: unter Kapitel-Banner und Begriff,
ueber den Untertiteln, links der rechten Safe Zone). Sie poppen beim Wort bei_wort.
Loop: Szene 8 endet in der Kamera- und Bildposition des ersten Frames; die '3' schrumpft zum Schluss weg und poppt
in Szene 1 wieder auf.
"""
import json
import math
import os
import sys
from pathlib import Path

from mathutils import Vector, Matrix

import characters as C
import look as L
import props as PR
from anim import ease_out, ease_in_out, window, lerp, clamp01
from choreo.common import Ctx, V

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "props"))
import hook_drei_sekunden as HB  # noqa: E402
import kalle_vermieter as KV  # noqa: E402

FPS = 30
WEG = V(400, 0, 0)
SX_KALLE = {"links": -0.46, "rechts": 0.46}
SY_KALLE = 0.17
SPALTE = {"links": 715, "rechts": 330}          # x der Bausteine (Kalle gegenueber)
# y-Positionen der Bausteine je Szene (Pixel im 1080x1920-Bild), Reihenfolge wie im Feld elemente
LAYOUT = {0: [720, 1010], 1: [640, 930], 2: [740, 1120], 3: [680, 940, 1120], 4: [640, 930], 5: [620, 830, 1060],
          6: [720, 1050], 7: [720]}
# Kamera je Szene: (Azimut in Grad, Abstand zum Gesicht, Brennweite) am Anfang und am Ende
START = (8.0, 4.6, 30.0)
KAMERA = {0: (START, (8.0, 3.2, 34.0)), 1: ((-8.0, 3.6, 34.0), (-8.0, 3.1, 34.0)), 2: ((-14.0, 3.4, 34.0), (10.0, 3.4, 34.0)),
          3: ((6.0, 2.9, 34.0), (6.0, 3.8, 34.0)), 4: ((10.0, 3.8, 34.0), (10.0, 3.2, 34.0)), 5: ((12.0, 3.4, 34.0), (-12.0, 3.4, 34.0)),
          6: ((-4.0, 4.3, 34.0), (-4.0, 3.8, 36.0)), 7: ((8.0, 5.2, 30.0), START)}


def _episode(slug):
    root = Path(__file__).resolve().parent.parent.parent / "episodes"
    for p in sorted(root.glob(f"folge-*-{slug}.json")):
        return json.loads(p.read_text())
    return {"szenen": []}


def direct(W):
    c = Ctx(W)
    T, k, b, N = c.T, c.k, c.b, c.N
    ST = c.sets["studio"]
    sc = c.sc
    S = [(s["f0"], s["f1"]) for s in sc]
    coll = W.coll
    cam = W.cam
    ep = _episode(W.tl["slug"])
    ez = ep.get("szenen", [])

    def wd(i, core):
        cl = core.lower()
        ws = sc[i]["words"]
        for w in ws:
            if w["w"].strip(".,!?:…–").lower() == cl:
                return w["f0"]
        for w in ws:
            if cl in w["w"].strip(".,!?:…–").lower():
                return w["f0"]
        return sc[i]["f0"] + 6

    def hl(i):
        ws = [w["f0"] for w in sc[i]["words"] if w["hl"]]
        return ws[0] if ws else sc[i]["f0"] + 6

    def cue(f, kind, g=1.0):
        c.cue(int(f), kind, g)

    def seite(i):
        return ez[i].get("kalle_pos", "links") if i < len(ez) else "links"

    W.loop_frames = 14
    K = V(ST.kalle)
    FACE = K + V(0, -0.22, 1.82)
    cam.focus_fn = lambda f: Vector(FACE)
    W.anchors["kalle_face"] = L.empty("anchor_kalle_face", k.head, (0, -0.25, 0.28), coll)

    # ------------------------------------------------------------ Grundbewegung
    C.kalle_idle(T, k, 0, N - 1, seed=7)
    C.follow_through(T, k.hat, k.head, "rotation_euler", 2, 0.9, 3, 0, N - 1)
    C.follow_through(T, k.skirt, k.hips, "rotation_euler", 1, 1.2, 4, 0, N - 1)
    C.pose(T, k, "arms_rest", -10, None, 1, 1, weight=0.6, settle=False)
    for i, s in enumerate(sc):
        C.kalle_lipsync(T, k, s, s["f0"], s["f1"])
        for w in s["words"]:
            if w["hl"]:
                cam.punch.append(w["f0"])
    cam.drift_env = lambda f: min(1.0, f / 10.0, max(0.0, (N - 7 - f) / 10.0))
    T.set(k.root, "location", lambda f: tuple(K), 0, N)
    T.set(k.root, "rotation_euler", lambda f: (0, 0, 0), 0, N)
    T.set(b.root, "location", lambda f: tuple(WEG), 0, N)           # Byte spricht in dieser Folge nicht
    if getattr(k, "cloth", None) is not None:
        k.cloth.scale = (0, 0, 0)
    PR.ambient_motes(T, coll, "funken", tuple(K + V(0.0, -0.6, 1.8)), (2.6, 1.4, 1.4), 34, 140, 0, N - 1,
                     color_kind="sparkt", drift=0.07, scale=0.7)
    KV.mehlstaub(T, coll, "staub", K + V(0, -0.4, 1.6), (1.8, 1.0, 1.0), 0, N - 1, count=24, seed=41)

    # ------------------------------------------------------------ Kamera: Kalle links oder rechts im Bild
    def szene(f):
        return next((j for j, x in enumerate(sc) if x["f0"] <= f < x["f1"]), len(sc) - 1)

    def param(f):
        i = szene(f)
        f0, f1 = S[i]
        a, e = KAMERA[i]
        if ez and ez[i].get("kamera") == "harter_zoom":
            fh = hl(i)
            t = ease_out((f - fh) / 5) if f >= fh else 0.0
        elif i == len(sc) - 1:
            t = ease_in_out((f - f0) / max(1, (N - 8) - f0))
        else:
            t = ease_in_out((f - f0) / max(1, f1 - f0))
        return tuple(lerp(x, y, t) for x, y in zip(a, e)), seite(i)

    def basis(f):
        (az, D, lens), sd = param(f)
        a, el = math.radians(az), math.radians(5.0)
        pos = FACE + V(D * math.sin(a) * math.cos(el), -D * math.cos(a) * math.cos(el), D * math.sin(el))
        d = (FACE - pos).normalized()
        r = d.cross(V(0, 0, 1)).normalized()
        u = r.cross(d)
        h = D * 18.0 / lens
        w = h * 1080 / 1920
        sx_k = SX_KALLE[sd] - (0.1 if szene(f) == 6 else 0.0)        # Szene 7: Jubel-Arme bleiben aus dem Bausteinfeld
        ziel = FACE - r * (sx_k * w) - u * (SY_KALLE * h)
        return pos, ziel, lens

    for i in range(len(sc)):
        f0, f1 = S[i]
        cam.add_shot(f0, f1 if i < len(sc) - 1 else N, basis)
        if i > 0:
            cam.whips.append((f0, 1 if i % 2 else -1))
            cue(f0 - 3, "whoosh", 0.4)

    def an_kamera(obj, f0, f1, x_px, y_px):
        """Haelt ein Objekt bildfest an (x_px, y_px), knapp vor der Schaerfeebene, Masse in Bildpixeln (HB.PX)."""
        sx, sy = (x_px - 540) / 540, (960 - y_px) / 960

        def m_(f):
            pos, ziel, lens = basis(f)
            d = ziel - pos
            D = d.length * 0.93
            d.normalize()
            r = d.cross(V(0, 0, 1)).normalized()
            u = r.cross(d)
            h = D * 18.0 / lens
            w = h * 1080 / 1920
            p = pos + d * D + r * (sx * w) + u * (sy * h)
            return p, Matrix((r, d, u)).transposed().to_euler(), (2 * w / 1080) / HB.PX
        T.set(obj, "location", lambda f: tuple(m_(f)[0]), f0, f1)
        T.set(obj, "rotation_euler", lambda f: tuple(m_(f)[1]), f0, f1)
        T.set(obj, "scale", lambda f: (m_(f)[2],) * 3, f0, f1)
        return lambda f: m_(f)[0]

    # ------------------------------------------------------------ Szenen: Reaktion, Bausteine, Gesten
    for i, s in enumerate(sc):
        f0, f1 = S[i]
        sd = seite(i)
        C.kalle_react(T, k, s.get("reaktion") or "neutral", hl(i), hold=max(10, f1 - hl(i) - 4), speaking=True, hat=False)
        elemente = ez[i].get("elemente", []) if i < len(ez) else []
        ys = LAYOUT.get(i, [])
        letzte = i == len(sc) - 1
        for j, e in enumerate(elemente):
            typ, text = e["typ"], e.get("text", "")
            nm = f"s{i + 1}_{typ}{j}"
            if typ == "zahl":
                el = HB.zahl(coll, nm, text)
            elif typ == "badge_rot":
                el = HB.badge_rot(coll, nm, text)
            elif typ == "sticker_gelb":
                el = HB.sticker_gelb(coll, nm, text)
            elif typ == "banner_blau":
                el = HB.banner_blau(coll, nm, text)
            elif typ == "ring":
                el = HB.ring(coll, nm, text, e.get("farbe", "rot"))
            elif typ == "kreuz_rot":
                el = HB.kreuz_rot(coll, nm, text)
            elif typ == "haken_gruen":
                el = HB.haken_gruen(coll, nm, text)
            elif typ == "handy":
                el = HB.handy(coll, nm, e.get("inhalt", ""), hoehe=480)
            else:
                continue
            f_e = wd(i, e["bei_wort"]) - 2 if e.get("bei_wort") else f0 + 6
            f_e = max(f0, f_e)
            if i == 0 and j == 0:
                f_e = -8                                    # steht im ersten Frame (wie am Ende), wippt nach
            f_aus = (N + 20) if letzte else f1 - 6
            y = ys[j] if j < len(ys) else 760 + 250 * j
            x = SPALTE[sd] + {(6, 0): 50, (6, 1): 15}.get((i, j), 0)      # Szene 7: Platz fuer die Jubel-Arme
            ort = an_kamera(el.root, 0, N - 1, x, y)
            HB.erscheinen(T, el, f_e, f_aus, landen=KV.landen, phase=j)
            if i == 0 and j == 0:
                KV.landen(T, el.inner, 0, staerke=0.18, dauer=10)
            cue(f_e + 1, "pop", 0.7)
            if typ == "ring":
                anteil = float("".join(ch for ch in text if ch.isdigit()) or 0) / 100
                HB.ring_fuellen(T, el, f_e + 4, anteil, dauer=18)
            elif typ == "kreuz_rot":
                HB.kreuz_auf(T, el, f_e + 3)
                cue(f_e + 3, "buzz", 0.6)
            elif typ == "haken_gruen":
                HB.haken_auf(T, el, f_e + 3)
                cue(f_e + 3, "ding", 0.8)
            elif typ == "handy":
                wisch = wd(i, "wischt")
                HB.gruppe(T, el, f_e + 6, wisch, f1 + 2)
                cue(wisch, "whoosh", 0.5)
            # Kalle zeigt kurz auf den Baustein und schaut hin
            if f_e > f0 + 2 and f_e < f1 - 12:
                if sd == "links":
                    zeig = {"sh_L": (-0.55, -0.1, -0.15), "el_L": (-1.0, 0, 0), "head": (0.06, 0, -0.18)}   # Hand hoch, nicht ins Bausteinfeld
                else:
                    zeig = {"sh_R": (-0.55, 0.1, 0.15), "el_R": (-1.0, 0, 0), "head": (0.06, 0, 0.18)}
                C.pose(T, k, zeig, f_e - 3, min(f1 - 4, f_e + 22), 5, 7)
                C.kalle_look(T, k, ort, f_e - 2, min(f1 - 4, f_e + 18), ramp=4)
