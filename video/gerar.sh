#!/usr/bin/env bash
# Gera o vídeo completo a partir da gravação de tela original.
# Uso: ./gerar.sh <gravacao_original.mp4> [pasta_de_trabalho]
# Requisitos: python3 (pillow, numpy, scipy, edge-tts) e ffmpeg.
set -euo pipefail
cd "$(dirname "$0")"
ORIG="$1"
WORK="${2:-$(mktemp -d)}"
mkdir -p "$WORK/build" "$WORK/src_frames"
python3 src/prep_assets.py
python3 src/narration.py "$WORK/build"
ffmpeg -v error -y -i "$ORIG" -vf fps=30 -q:v 2 "$WORK/src_frames/%04d.jpg"
python3 src/music.py "$WORK/build"
python3 src/render.py "$WORK/build" "$WORK/src_frames" "$WORK/build/video_noaudio.mp4" --workers 4
src/mix.sh "$WORK/build" ARAMATTI_reforma_viral.mp4
echo "Pronto: ARAMATTI_reforma_viral.mp4"
