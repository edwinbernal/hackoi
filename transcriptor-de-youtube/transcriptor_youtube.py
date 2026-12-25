"""Descarga las transcripciones de los videos de un canal, una lista o un video de YouTube.

Uso:
    python -m pip install -U yt-dlp
    python transcriptor_youtube.py
    python transcriptor_youtube.py https://www.youtube.com/@canal --idioma es --maximo 20

Toma los subtítulos que YouTube ya tiene, escritos o automáticos. No descarga los videos.
Si se detiene, al repetir la orden continúa con los que faltan.
"""
import argparse
import csv
import html
import json
import re
import sys
import time
from pathlib import Path

try:
    import yt_dlp
except ImportError:
    yt_dlp = None

SIN_SUBTITULOS = "Sin subtítulos"


def direccion(texto):
    """Acepta @canal, la dirección de un canal, una lista o un video."""
    texto = texto.strip()
    if texto.startswith("@"):
        texto = "https://www.youtube.com/" + texto
    elif "://" not in texto:
        texto = "https://" + texto
    if not re.match(r"https?://((www|m)\.)?(youtube\.com|youtu\.be)/", texto):
        raise ValueError("Escribe la dirección de un canal, una lista o un video de YouTube. Ejemplo: @canal")
    return texto


def aplanar(info, vistos=None):
    """Un canal trae pestañas (videos, directos, shorts) y cada una su propia lista."""
    vistos = set() if vistos is None else vistos
    for e in info.get("entries") or []:
        if not e:
            continue
        if e.get("entries") is not None:
            yield from aplanar(e, vistos)
        elif e.get("id") and e["id"] not in vistos:
            vistos.add(e["id"])
            yield e


def elegir(info, idioma):
    """Devuelve (idioma, clase, formatos). Prefiere los subtítulos escritos por personas."""
    def buscar(pistas, codigo):
        if codigo in pistas:
            return codigo
        return next((c for c in sorted(pistas) if c.split("-")[0] == codigo.split("-")[0]), None)

    escritos = {c: f for c, f in (info.get("subtitles") or {}).items() if c != "live_chat"}
    autos = info.get("automatic_captions") or {}
    original = next((c[:-5] for c in autos if c.endswith("-orig")), None) or info.get("language")
    original = original or next((f["language"] for f in info.get("formats") or [] if f.get("language")), None)
    if idioma:
        c = buscar(escritos, idioma)
        if c:
            return c, "escritos", escritos[c]
        if original and original.split("-")[0] == idioma.split("-")[0]:
            c = original + "-orig" if original + "-orig" in autos else buscar(autos, original)
            if c:
                return original, "automáticos", autos[c]
        c = buscar(autos, idioma)
        return (c, "traducción automática", autos[c]) if c else None
    if original:
        c = buscar(escritos, original)
        if c:
            return c, "escritos", escritos[c]
        c = original + "-orig" if original + "-orig" in autos else buscar(autos, original)
        if c:
            return original, "automáticos", autos[c]
    if escritos:
        # YouTube no dijo el idioma original: español, si no inglés, si no el primero.
        c = buscar(escritos, "es") or buscar(escritos, "en") or sorted(escritos)[0]
        return c, "escritos", escritos[c]
    return None


def leer_json3(datos):
    """Convierte los subtítulos en párrafos: corta tras una pausa larga o un tramo extenso."""
    parrafos, actual, fin, letras = [], [], None, 0
    for e in json.loads(datos).get("events", []):
        texto = html.unescape("".join(s.get("utf8", "") for s in e.get("segs") or []))
        texto = " ".join(texto.replace("\u200b", "").split())
        if not texto:
            continue
        inicio = e.get("tStartMs", 0)
        pausa = fin is not None and inicio - fin > 2500
        if actual and (pausa or letras > 1200 or (letras > 500 and actual[-1][-1] in ".?!")):
            parrafos.append(" ".join(actual))
            actual, letras = [], 0
        actual.append(texto)
        letras += len(texto) + 1
        fin = max(fin or 0, inicio + e.get("dDurationMs", 0))
    if actual:
        parrafos.append(" ".join(actual))
    return "\n\n".join(parrafos)


def nombre_archivo(fecha, titulo, codigo):
    titulo = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", titulo).split())[:80].rstrip(". ")
    return " ".join(p for p in (fecha, titulo, f"[{codigo}]") if p) + ".txt"


def transcribir(ydl, codigo, idioma):
    """Devuelve los datos del video y su texto."""
    url = "https://www.youtube.com/watch?v=" + codigo
    info = ydl.extract_info(url, download=False, process=False)
    f = info.get("upload_date") or ""
    fila = {"fecha": f"{f[:4]}-{f[4:6]}-{f[6:]}" if len(f) == 8 else "", "titulo": info.get("title") or codigo,
            "direccion": url, "idioma": "", "clase": "", "palabras": 0, "archivo": "", "estado": SIN_SUBTITULOS}
    pista = elegir(info, idioma)
    formato = next((x for x in pista[2] if x.get("ext") == "json3"), None) if pista else None
    if not formato:
        return fila, ""
    with ydl.urlopen(formato["url"]) as r:
        texto = leer_json3(r.read().decode("utf-8"))
    if texto:
        fila.update(idioma=pista[0], clase=pista[1], palabras=len(texto.split()), estado="Listo")
    return fila, texto


def guardar_indice(carpeta, filas):
    campos = ["fecha", "titulo", "direccion", "idioma", "clase", "palabras", "archivo", "estado"]
    with open(carpeta / "indice.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, campos)
        w.writeheader()
        for fila in filas:
            # Un título que empieza por = + - @ se ejecutaría como fórmula al abrirlo en Excel.
            w.writerow({**fila, "titulo": ("'" if fila["titulo"][:1] in "=+-@" else "") + fila["titulo"]})
    with open(carpeta / "todas-las-transcripciones.md", "w", encoding="utf-8") as f:
        for fila in filas:
            if fila["estado"] == "Listo":
                cuerpo = (carpeta / fila["archivo"]).read_text(encoding="utf-8").split("\n\n", 1)[1]
                f.write(f"# {fila['titulo']}\n\n{fila['fecha']} · {fila['direccion']}\n\n{cuerpo}\n\n")


def cargar_avance(carpeta):
    ruta = carpeta / "avance.json"
    try:
        filas = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}
    except ValueError:
        filas = {}
    # Los videos sin subtítulos se consultan otra vez: YouTube puede tardar en crearlos.
    return {k: v for k, v in filas.items() if v["estado"] == "Listo" and (carpeta / v["archivo"]).exists()}


def descargar(origen, idioma="", maximo=0, pausa=2.0, destino=".", avisar=print):
    opciones = {"quiet": True, "no_warnings": True, "skip_download": True}
    with yt_dlp.YoutubeDL({**opciones, "extract_flat": True,
                           **({"playlistend": maximo} if maximo else {})}) as ydl:
        info = ydl.extract_info(origen, download=False)
    videos = list(aplanar(info)) if info.get("entries") is not None else [info]
    if maximo:
        videos = videos[:maximo]
    if not videos:
        raise ValueError("No encontré videos públicos en esa dirección.")
    base = info.get("channel") or info.get("title") or "youtube"
    carpeta = Path(destino) / ("Transcripciones " + nombre_archivo("", base, "x")[:-8].strip())
    carpeta.mkdir(parents=True, exist_ok=True)
    avance, fallos_seguidos = cargar_avance(carpeta), 0
    # El avance se separa por idioma: pedir otro idioma vuelve a descargar.
    clave = lambda codigo: f"{codigo}:{idioma or 'original'}"
    avisar(f"{len(videos)} videos. Guardo en {carpeta.resolve()}")
    try:
        with yt_dlp.YoutubeDL(opciones) as ydl:
            for n, v in enumerate(videos, 1):
                if clave(v["id"]) in avance:
                    continue
                try:
                    fila, texto = transcribir(ydl, v["id"], idioma)
                    fallos_seguidos = 0
                except (yt_dlp.utils.YoutubeDLError, OSError, ValueError) as e:
                    motivo = " ".join(re.sub(r"\x1b\[[\d;]*m", "", str(e)).split())[:200]
                    fila, texto = {"fecha": "", "titulo": v.get("title") or v["id"], "idioma": "", "clase": "",
                                   "direccion": "https://www.youtube.com/watch?v=" + v["id"], "palabras": 0,
                                   "archivo": "", "estado": "Error: " + motivo}, ""
                    fallos_seguidos += 1
                if texto:
                    marca = f"{v['id']} {idioma}" if idioma else v["id"]
                    fila["archivo"] = nombre_archivo(fila["fecha"], fila["titulo"], marca)
                    (carpeta / fila["archivo"]).write_text(
                        f"{fila['titulo']}\n{fila['direccion']}\nSubtítulos {fila['clase']} ({fila['idioma']})"
                        f"\n\n{texto}\n", encoding="utf-8")
                avance[clave(v["id"])] = fila
                (carpeta / "avance.json").write_text(json.dumps(avance, ensure_ascii=False), encoding="utf-8")
                avisar(f"{n}/{len(videos)} {fila['estado']}: {fila['titulo']}")
                if fallos_seguidos == 5:
                    avisar("Cinco errores seguidos: YouTube puede estar limitando las consultas. "
                           "Espera unas horas y repite la misma orden para continuar.")
                    break
                time.sleep(pausa)
    except KeyboardInterrupt:
        avisar("Detenido. Al repetir la orden continúa con los que faltan.")
    filas = [avance[clave(v["id"])] for v in videos if clave(v["id"]) in avance]
    guardar_indice(carpeta, filas)
    return carpeta, filas


def main():
    p = argparse.ArgumentParser(description="Descarga las transcripciones de un canal, lista o video de YouTube.")
    p.add_argument("origen", nargs="?", help="@canal o dirección de YouTube")
    p.add_argument("--idioma", default="", help="por ejemplo es; sin él usa el idioma original de cada video")
    p.add_argument("--maximo", type=int, default=0, help="cuántos videos, empezando por los primeros de la lista")
    p.add_argument("--pausa", type=float, default=2, help="segundos entre videos (2)")
    p.add_argument("--carpeta", default=".", help="dónde guardar")
    a = p.parse_args()
    if yt_dlp is None:
        sys.exit("Falta un componente gratuito. Instálalo con esta orden y vuelve a intentar:\n"
                 "    python -m pip install -U yt-dlp")
    interactivo = not a.origen
    if interactivo:
        a.origen = input("Canal, lista o video (por ejemplo @canal): ")
        n = input("¿Cuántos videos? Enter para todos: ").strip()
        a.maximo = int(n) if n.isdigit() else 0
    try:
        carpeta, filas = descargar(direccion(a.origen), a.idioma, max(0, a.maximo), max(0, a.pausa), a.carpeta)
        listos = sum(f["estado"] == "Listo" for f in filas)
        sin = sum(f["estado"] == SIN_SUBTITULOS for f in filas)
        print(f"\n{listos} transcripciones, {sin} videos sin subtítulos, {len(filas) - listos - sin} con error."
              f"\nGuardado en {carpeta.resolve()}")
    except (ValueError, OSError, yt_dlp.utils.YoutubeDLError) as e:
        print(f"No pude hacerlo: {e}")
        if not interactivo:
            sys.exit(1)
    if interactivo:
        input("Enter para cerrar.")


if __name__ == "__main__":
    main()
