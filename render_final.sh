#!/usr/bin/env bash
# Finales Video: Cycles, 1080x1350, 64 Samples + Denoising, Bewegungsunschaerfe, danach MP4 mit Filmkorn.
# Fortsetzbar: bereits fertige Frames werden uebersprungen.
set -euo pipefail
cd "$(dirname "$0")"
BLENDER="${BLENDER:-blender}"
FRAMES=output/work/frames_final
mkdir -p "$FRAMES"
# Platzhalter abgebrochener Frames (leere Dateien) entfernen, damit sie neu gerendert werden
find "$FRAMES" -name 'f_*.png' -size 0 -delete
exec "$BLENDER" -b output/work/shirt_render.blend -P shirt_scene.py -- \
  render --engine cycles --pct 100 --samples "${SAMPLES:-64}" --tag final
