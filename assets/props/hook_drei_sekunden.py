"""Bausteine fuer 'Drei Sekunden entscheiden' (folge-14-hook-drei-sekunden).

Die Vorlage beschreibt Bausteine einer Erklaer-Ebene (zahl, badge_rot, sticker_gelb, banner_blau, ring, kreuz_rot,
handy, haken_gruen). Die eingefrorene Engine 2.5 hat dafuer keine 2D-Ebene, darum sind sie flache 3D-Karten, die die
Regie in der Schaerfeebene der Kamera an feste Bildpositionen setzt (wirken wie Overlays, bleiben bildfest).
Masseinheit hier: 1 Pixel des 1080x1920-Bildes = 0,001 Einheiten; die Regie skaliert auf Weltmasse.
Vorderseite -Y, Mittelpunkt im Ursprung. Leuchten fuer Workbench ueber diffuse_color. Keine Logos.
"""
import math

import look as L
import props as PR
from anim import ease_out, ease_out_back, pop, unpop, clamp01

P = PR.P
PX = 0.001
ROT = "#E5484D"
GELB = "#FFD23F"
BLAU = "#2F6FEB"
GRUEN = "#3DDC84"
TURQ = "#2EE6D6"
NAVY = "#141228"
WEISS = "#FBF8F0"

# Laufweiten der Schrift LilitaOne (Anteil der Schriftgroesse, mit PIL gemessen)
_W = {'A': 0.655, 'B': 0.594, 'C': 0.561, 'D': 0.616, 'E': 0.493, 'F': 0.472, 'G': 0.621, 'H': 0.644, 'I': 0.429, 'J': 0.462,
      'K': 0.62, 'L': 0.435, 'M': 0.907, 'N': 0.648, 'O': 0.696, 'P': 0.57, 'Q': 0.706, 'R': 0.59, 'S': 0.531, 'T': 0.502,
      'U': 0.628, 'V': 0.661, 'W': 0.953, 'X': 0.683, 'Y': 0.615, 'Z': 0.563, 'Ä': 0.655, 'Ö': 0.696, 'Ü': 0.628, '0': 0.639,
      '1': 0.406, '2': 0.525, '3': 0.528, '4': 0.598, '5': 0.524, '6': 0.575, '7': 0.5, '8': 0.57, '9': 0.565, '%': 0.798,
      '+': 0.602, ' ': 0.188, '-': 0.525, '.': 0.229, ',': 0.305, '?': 0.584, '!': 0.287, '/': 0.573}


def breite(text, size):
    return sum(_W.get(c, 0.6) for c in text) * size


def _txt(name, s, size, mat, parent, loc, coll):
    return L.text(name, s, size, mat, parent, loc, coll, extrude=0.004 * size / 0.06, rot=(math.pi / 2, 0, 0), font=L.font(),
                  align="CENTER")


def _m(name, col, strength=1.0):
    return L.mat(name, col, 0.45, emit=col, strength=strength)


def _grund(coll, name):
    root = L.empty(name, coll=coll)
    inner = L.empty(f"{name}_in", root, (0, 0, 0), coll)
    root.scale = (0, 0, 0)
    return root, inner


def _karte(coll, name, zeilen, farbe, tinte, size, rand=None, pad=34, hoehe=None):
    """Abgerundete Karte mit einer oder zwei Textzeilen. Masse in Pixeln -> Einheiten."""
    root, inner = _grund(coll, name)
    s = size * PX
    w = max(breite(z, s) for z in zeilen) + 2 * pad * PX
    h = hoehe * PX if hoehe else s * (1.25 * len(zeilen) + 0.45)
    if rand:
        L.box(f"{name}_rand", (w + 0.014, 0.012, h + 0.014), _m(f"hk_rand_{rand}", rand, 1.2), inner, (0, 0.008, 0), coll, bevel=min(0.03, h / 3))
    L.box(f"{name}_b", (w, 0.02, h), _m(f"hk_karte_{farbe}", farbe, 1.1), inner, (0, 0, 0), coll, bevel=min(0.026, h / 3.2))
    m_t = _m(f"hk_tinte_{tinte}", tinte, 1.0)
    n = len(zeilen)
    for i, z in enumerate(zeilen):
        zc = (n - 1) / 2 * 1.2 * s - i * 1.2 * s
        _txt(f"{name}_t{i}", z, s, m_t, inner, (0, -0.014, zc - 0.33 * s), coll)
    return P(root=root, inner=inner, w=w, h=h)


# ------------------------------------------------------------------ Bausteine
def zahl(coll, name, text, d=330):
    """Grosse Zahl auf dunkler Scheibe mit tuerkisem Ring und weichem Schein."""
    root, inner = _grund(coll, name)
    r = d / 2 * PX
    L.cyl(f"{name}_schein", r * 1.22, 0.004, 40, L.mat("hk_schein", TURQ, 0.3, emit=TURQ, strength=1.0, alpha=0.22), inner, (0, 0.02, 0), coll, axis="Y")
    L.cyl(f"{name}_scheibe", r, 0.02, 48, _m("hk_scheibe", NAVY, 0.6), inner, (0, 0, 0), coll, axis="Y")
    L.torus(f"{name}_ring", r, 0.012, 48, 6, _m("hk_ring_t", TURQ, 3.0), inner, (0, -0.012, 0), coll, axis="Y")
    s = d * 0.62 * PX
    _txt(f"{name}_t", text, s, _m("hk_zahl", WEISS, 1.4), inner, (0, -0.016, -0.33 * s), coll)
    return P(root=root, inner=inner, w=2 * r, h=2 * r)


def badge_rot(coll, name, text, size=58):
    return _karte(coll, name, [text], ROT, WEISS, size, rand=WEISS)


def sticker_gelb(coll, name, text, size=56, max_breite=430):
    zeilen = [text]
    if breite(text, size * PX) + 0.068 > max_breite * PX and " " in text:          # zweizeilig umbrechen
        ws = text.split()
        k = min(range(1, len(ws)), key=lambda j: abs(breite(" ".join(ws[:j]), 1) - breite(" ".join(ws[j:]), 1)))
        zeilen = [" ".join(ws[:k]), " ".join(ws[k:])]
    k_ = _karte(coll, name, zeilen, GELB, NAVY, size, rand=WEISS)
    k_.inner.rotation_euler = (0, math.radians(4), 0)
    return k_


def banner_blau(coll, name, text, size=60):
    k_ = _karte(coll, name, [text], BLAU, WEISS, size, pad=40)
    m = _m(f"hk_karte_{BLAU}", BLAU, 1.1)
    hw, hh = k_.w / 2, k_.h / 2
    L.poly_flat(f"{name}_spitze", [(hw - 0.01, hh), (hw + hh * 0.8, 0), (hw - 0.01, -hh)], 0.02, m, k_.inner, (0, 0, 0), coll)
    return k_


def ring(coll, name, text, farbe="rot", d=330, n=60):
    """Fortschrittsring (n Segmente) mit Zahl in der Mitte. fuellen() laesst die Segmente bis zum Prozentwert erscheinen."""
    root, inner = _grund(coll, name)
    col = ROT if farbe == "rot" else GRUEN
    r = d / 2 * PX
    L.cyl(f"{name}_scheibe", r * 0.86, 0.02, 48, _m("hk_scheibe", NAVY, 0.6), inner, (0, 0.004, 0), coll, axis="Y")
    L.torus(f"{name}_bahn", r, 0.02, 60, 6, _m("hk_bahn", "#3A3658", 0.5), inner, (0, 0.006, 0), coll, axis="Y")
    m_s = _m(f"hk_ring_{farbe}", col, 2.2)
    segs = []
    for i in range(n):
        a = math.pi / 2 - 2 * math.pi * (i + 0.5) / n              # im Uhrzeigersinn ab 12 Uhr
        piv = L.empty(f"{name}_sp{i}", inner, (r * math.cos(a), -0.014, r * math.sin(a)), coll)
        piv.rotation_euler = (0, -a + math.pi / 2, 0)
        L.box(f"{name}_s{i}", (2 * math.pi * r / n * 1.05, 0.02, 0.05), m_s, piv, (0, 0, 0), coll)
        piv.scale = (0, 0, 0)
        segs.append(piv)
    s = d * 0.3 * PX
    _txt(f"{name}_t", text, s, _m("hk_zahl", WEISS, 1.4), inner, (0, -0.02, -0.33 * s), coll)
    return P(root=root, inner=inner, segs=segs, w=2 * r, h=2 * r)


def kreuz_rot(coll, name, text, d=120, size=44):
    """Rotes Kreuz im weissen Kreis, darunter rotes Schild."""
    root, inner = _grund(coll, name)
    r = d / 2 * PX
    kz = L.empty(f"{name}_kreuz", inner, (0, 0, 0.075), coll)
    L.cyl(f"{name}_kreis", r, 0.02, 40, _m("hk_weiss", WEISS, 1.2), kz, (0, 0, 0), coll, axis="Y")
    for sgn in (1, -1):
        b = L.box(f"{name}_x{sgn}", (r * 1.4, 0.03, r * 0.32), _m(f"hk_karte_{ROT}", ROT, 1.1), kz, (0, -0.012, 0), coll, bevel=0.008)
        b.rotation_euler = (0, sgn * math.pi / 4, 0)
    sch = badge_rot(coll, f"{name}_schild", text, size=size)
    sch.root.parent = inner
    sch.root.location = (0, 0, -0.06)
    sch.root.scale = (1, 1, 1)
    return P(root=root, inner=inner, kreuz=kz, schild=sch.inner, w=sch.w, h=0.2)


def haken_gruen(coll, name, text, d=130, size=56):
    """Gruener Kreis mit weissem Haken, darunter gruenes Schild."""
    root, inner = _grund(coll, name)
    r = d / 2 * PX
    hk = L.empty(f"{name}_haken", inner, (0, 0, 0.085), coll)
    L.cyl(f"{name}_kreis", r, 0.02, 40, _m(f"hk_karte_{GRUEN}", GRUEN, 1.2), hk, (0, 0, 0), coll, axis="Y")
    s = r
    L.poly_flat(f"{name}_h", [(-0.55 * s, 0.0), (-0.38 * s, -0.17 * s), (-0.12 * s, -0.42 * s), (0.6 * s, 0.38 * s), (0.42 * s, 0.55 * s),
                              (-0.12 * s, -0.05 * s), (-0.38 * s, 0.17 * s)], 0.02, _m("hk_weiss", WEISS, 1.2), hk, (0, -0.016, 0), coll)
    sch = _karte(coll, f"{name}_schild", [text], GRUEN, NAVY, size, rand=WEISS)
    sch.root.parent = inner
    sch.root.location = (0, 0, -0.065)
    sch.root.scale = (1, 1, 1)
    return P(root=root, inner=inner, haken=hk, schild=sch.inner, w=sch.w, h=0.22)


def handy(coll, name, inhalt="Testgruppe", hoehe=420):
    """Hochkant-Handy ohne Logo: Kopfzeile mit dem Inhalt, darunter eine kleine Testgruppe (6 Figuren)."""
    root, inner = _grund(coll, name)
    h = hoehe * PX
    w = h * 0.52
    L.box(f"{name}_g", (w, 0.025, h), _m("hk_handy", "#1E1C2E", 0.6), inner, (0, 0, 0), coll, bevel=0.025)
    L.box(f"{name}_scr", (w - 0.022, 0.004, h - 0.04), _m("hk_handy_scr", "#E9F6FB", 0.9), inner, (0, -0.013, 0), coll)
    L.box(f"{name}_kopf", (w - 0.04, 0.004, 0.06), _m(f"hk_karte_{TURQ}", TURQ, 1.4), inner, (0, -0.016, h / 2 - 0.06), coll, bevel=0.01)
    _txt(f"{name}_t", inhalt.upper(), 0.032, _m("hk_tinte_navy", NAVY, 1.0), inner, (0, -0.02, h / 2 - 0.071), coll)
    farben = ["#E0703D", "#3E8E6A", "#6C5BA8", "#C9944A", "#2E8C88", "#B5524F"]
    figs = []
    for i in range(6):
        x = (i % 3 - 1) * w * 0.28
        z = 0.02 - (i // 3) * 0.12
        fg = L.empty(f"{name}_f{i}", inner, (x, -0.02, z), coll)
        L.sphere(f"{name}_fk{i}", 0.022, 10, 6, (1, 0.5, 1), _m(f"hk_haut{i % 3}", ["#E7B08A", "#C98E68", "#F1C6A4"][i % 3], 0.8), fg, (0, 0, 0.032), coll)
        L.box(f"{name}_fb{i}", (0.05, 0.01, 0.045), _m(f"hk_fig{i}", farben[i], 1.0), fg, (0, 0, -0.012), coll, bevel=0.012)
        fg.scale = (0, 0, 0)
        figs.append(fg)
    return P(root=root, inner=inner, figs=figs, w=w, h=h)


# ------------------------------------------------------------------ Bewegung
def erscheinen(T, el, f, f_aus, f_ende=None, landen=None, phase=0.0):
    """Pop mit Ueberschwingen, kurzes Nachwippen (Squash), leichtes Schweben, Abgang mit unpop."""
    T.set(el.inner, "scale", lambda x: (pop(x, f, 7, 1.25) * (unpop(x, f_aus, 6) if x > f_aus else 1),) * 3 if f <= x < f_aus + 7 else (0, 0, 0),
          0, 10 ** 5)
    T.set(el.inner, "location", lambda x: (0, 0, 0.006 * math.sin((x - f) * 0.11 + phase)), f, f_aus + 7)
    if landen is not None:
        landen(T, el.inner, f + 7, staerke=0.22, dauer=8)
    T.add(el.inner, "rotation_euler", lambda x: (0, 0.12 * math.exp(-(x - f) / 6) * math.sin((x - f) * 0.9), 0), f, f + 24)


def ring_fuellen(T, rg, f, anteil, dauer=16):
    n = len(rg.segs)
    k = int(round(anteil * n))
    for i, sg in enumerate(rg.segs):
        if i >= k:
            continue
        fi = f + dauer * i / max(1, k)
        T.set(sg, "scale", lambda x, fi=fi: (pop(x, fi, 4, 1.4),) * 3, fi - 1, fi + 5)


def kreuz_auf(T, kz, f):
    """Kreuz knallt mit Wackeln herein."""
    T.set(kz.kreuz, "scale", lambda x: (pop(x, f, 6, 1.5),) * 3, f - 1, f + 7)
    T.set(kz.kreuz, "rotation_euler", lambda x: (0, 0.35 * math.exp(-(x - f) / 5) * math.sin((x - f) * 1.4), 0), f - 1, f + 24)
    T.set(kz.kreuz, "scale", lambda x: (0, 0, 0), 0, f - 1)


def haken_auf(T, hk, f):
    T.set(hk.haken, "scale", lambda x: (pop(x, f, 7, 1.4),) * 3, f - 1, f + 8)
    T.set(hk.haken, "scale", lambda x: (0, 0, 0), 0, f - 1)


def gruppe(T, hd, f_auf, f_wisch, f_end):
    """Figuren poppen nacheinander auf; ab f_wisch werden 5 von 6 nach links weggewischt (eine bleibt)."""
    for i, fg in enumerate(hd.figs):
        fa = f_auf + 2 * i
        fw = f_wisch + 2 * i if i != 4 else None
        base = tuple(fg.location)

        def scl(x, fa=fa, fw=fw):
            s = pop(x, fa, 5, 1.3)
            if fw is not None and x > fw:
                s *= max(0.0, 1 - (x - fw) / 8)
            return (s,) * 3
        T.set(fg, "scale", scl, 0, f_end)
        if fw is not None:
            T.set(fg, "location", lambda x, fw=fw, base=base: (base[0] - 0.12 * ease_out(clamp01((x - fw) / 8)), base[1], base[2]), fw - 1, fw + 9)
