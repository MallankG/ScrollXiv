#!/bin/sh
# Makes the small test video, thumbnail and captions. The results are committed, so tests need no ffmpeg.
cd "$(dirname "$0")" || exit 1
font=$(fc-match -f '%{file}' sans)
ffmpeg -y -loglevel error -f lavfi -i "color=c=0x0b0e13:s=360x640:r=12:d=12" -f lavfi -i "sine=f=330:d=12" \
  -vf "drawbox=x=40:y=180:w=90:h=90:color=0x58a6ff:t=fill,drawbox=x=230:y=180:w=90:h=90:color=0xf2cc60:t=fill,drawtext=fontfile=$font:text='Attention, step %{eif\:t\:d}':fontcolor=0xeef2f7:fontsize=28:x=(w-tw)/2:y=80" \
  -c:v libvpx-vp9 -b:v 40k -g 12 -c:a libopus -b:a 16k -movflags +faststart clip.mp4
ffmpeg -y -loglevel error -ss 3 -i clip.mp4 -frames:v 1 -q:v 5 clip.jpg
