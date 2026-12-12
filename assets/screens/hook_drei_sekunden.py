"""Studio-Screen fuer 'Drei Sekunden entscheiden' (folge-14-hook-drei-sekunden), 1280x720.

Ruhiger Hintergrund ohne Zahlen und ohne Logos: Abspiel-Symbol, das leicht pulsiert, und ein Fortschrittsbalken, der
sich je Szene fuellt (Nebenbewegung hinter Kalle).
"""
import math

from PIL import Image, ImageDraw

SW, SH = 1280, 720
BG = (18, 16, 31)
TURQ = (46, 230, 214)


def frame(tl, szene, f):
    f0, f1 = szene["f0"], szene["f1"]
    img = Image.new("RGB", (SW, SH), BG)
    d = ImageDraw.Draw(img)
    for x in range(0, SW, 64):
        d.line([(x, 0), (x, SH)], fill=(28, 26, 48), width=1)
    for y in range(0, SH, 64):
        d.line([(0, y), (SW, y)], fill=(28, 26, 48), width=1)
    k = 1 + 0.06 * math.sin(f * 0.2)
    cx, cy, r = SW / 2, SH / 2 - 40, 120 * k
    d.ellipse((cx - r * 1.5, cy - r * 1.5, cx + r * 1.5, cy + r * 1.5), outline=TURQ, width=10)
    d.polygon([(cx - r * 0.55, cy - r * 0.8), (cx - r * 0.55, cy + r * 0.8), (cx + r * 0.85, cy)], fill=TURQ)
    p = min(1.0, max(0.0, (f - f0) / max(1, f1 - f0)))
    d.rounded_rectangle((200, 600, 1080, 624), 12, fill=(40, 52, 72))
    d.rounded_rectangle((200, 600, 200 + 880 * p, 624), 12, fill=TURQ)
    return img
