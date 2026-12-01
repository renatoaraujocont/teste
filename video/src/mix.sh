#!/usr/bin/env bash
# Mixagem final: voz tratada + trilha com ducking + efeitos, normalizado em -14 LUFS.
# Uso: src/mix.sh <build_dir> <saida.mp4>
set -euo pipefail
B="$1"; OUT="$2"
VOZ="$B/narration.wav"; [ -f "$VOZ" ] || VOZ="$B/narration.mp3"
DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$B/video_noaudio.mp4")
ffmpeg -v error -y -i "$B/video_noaudio.mp4" -i "$VOZ" -i "$B/music.wav" -i "$B/sfx.wav" -filter_complex "
[1:a]aresample=44100,aformat=channel_layouts=stereo,adelay=300|300,highpass=f=70,
 equalizer=f=250:t=q:w=1:g=-2,equalizer=f=3500:t=q:w=1.2:g=2.5,equalizer=f=9500:t=q:w=1:g=1.5,
 acompressor=threshold=-20dB:ratio=3:attack=5:release=90:makeup=2,asplit=2[vo][vosc];
[2:a]volume=0.25[mus];
[mus][vosc]sidechaincompress=threshold=0.02:ratio=7:attack=25:release=380[musd];
[3:a]volume=0.42[fx];
[vo][musd][fx]amix=inputs=3:normalize=0:duration=longest,alimiter=limit=0.95,
 loudnorm=I=-14:TP=-1.5:LRA=11,atrim=0:${DUR}[aout]" \
  -map 0:v -map "[aout]" -c:v copy -c:a aac -b:a 192k -ar 44100 -movflags +faststart -t "$DUR" "$OUT"
echo "ok: $OUT"
