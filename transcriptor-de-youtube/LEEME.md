# Transcriptor de canales de YouTube

Guarda en texto lo que se dice en los videos de un canal, una lista o un video. Usa los subtítulos que YouTube ya tiene, escritos o automáticos. No descarga los videos.

## Qué entrega

- Un `.txt` por video.
- `todas-las-transcripciones.md`, con todo junto para trabajarlo con cualquier IA.
- `indice.csv`, que abre en Excel: fecha, título, dirección, idioma y estado.

## Cómo se usa

1. Instala Python 3.10 o superior: https://www.python.org/downloads/. En Windows marca "Add Python to PATH".
2. En la terminal: `python -m pip install -U yt-dlp`
3. Doble clic en `transcriptor_youtube.py`, o en la terminal: `python transcriptor_youtube.py @canal --maximo 20`

Con `--idioma es` pides un idioma. Sin esa opción usa el original de cada video. Si YouTube no informa cuál es, toma español y, si no hay, inglés. Si se detiene, repite la orden y continúa con los que faltan.

## Qué debes saber

- Los videos sin subtítulos no tienen texto que descargar.
- Los subtítulos automáticos traen errores: revísalos antes de publicar.
- YouTube limita las consultas seguidas. En canales grandes, trabaja por partes. Si deja de funcionar, actualiza yt-dlp con la orden del paso 2.
- Los términos de YouTube restringen la descarga automatizada. Úsalo con tus videos o con permiso; las palabras de otros tienen derechos de autor.

Uso libre y gratuito. Contacto: https://hackoi.com/proyectos/
