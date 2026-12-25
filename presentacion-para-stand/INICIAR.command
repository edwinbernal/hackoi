#!/bin/bash
# Lanzador para Mac: genera la lista de archivos y abre la presentacion en pantalla completa.
cd "$(dirname "$0")" || exit 1
{
  printf 'window.MEDIA_LIST = ['
  first=1
  find . -type f \( -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.jfif' -o -iname '*.heic' -o -iname '*.heif' -o -iname '*.png' -o -iname '*.gif' \
    -o -iname '*.webp' -o -iname '*.bmp' -o -iname '*.avif' -o -iname '*.svg' -o -iname '*.mp4' -o -iname '*.webm' \
    -o -iname '*.m4v' -o -iname '*.mov' \
    -o -iname '*.mp3' -o -iname '*.m4a' -o -iname '*.aac' -o -iname '*.ogg' -o -iname '*.oga' -o -iname '*.wav' -o -iname '*.flac' -o -iname '*.opus' \) -not -path '*/.*' | sed 's|^\./||' | LC_ALL=C sort | \
  while IFS= read -r f; do
    esc=${f//\\/\\\\}; esc=${esc//\"/\\\"}
    if [ $first -eq 1 ]; then first=0; else printf ','; fi
    printf '"%s"' "$esc"
  done
  printf '];\n'
} > lista.js
echo "Lista generada."

URL="file://$(pwd | sed 's/ /%20/g')/index.html"
FLAGS=(--kiosk --autoplay-policy=no-user-gesture-required --allow-file-access-from-files --no-first-run --user-data-dir=/tmp/presentacion-stand)
if [ -d "/Applications/Google Chrome.app" ]; then
  open -na "Google Chrome" --args "${FLAGS[@]}" "$URL"
elif [ -d "/Applications/Microsoft Edge.app" ]; then
  open -na "Microsoft Edge" --args "${FLAGS[@]}" "$URL"
else
  open index.html
fi
