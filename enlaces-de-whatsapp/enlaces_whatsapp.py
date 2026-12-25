"""Saca todos los enlaces de un chat de WhatsApp exportado y arma un directorio.

Uso:
    python enlaces_whatsapp.py "Chat de WhatsApp.txt"
    python enlaces_whatsapp.py chat.zip --sin-titulos

Crea enlaces.html (para leer y buscar) y enlaces.csv (para Excel) junto al chat.
Solo usa la biblioteca estándar de Python 3.8 o superior.
El chat no se sube a ningún lado. Para buscar cada título, el programa visita
el enlace; con --sin-titulos no se conecta a internet.
"""
import argparse
import csv
import html
import re
import sys
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HORA = r"\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]\.?\s*m\.?)?"
FECHA = r"\d{1,4}[/.-]\d{1,2}[/.-]\d{2,4}"
# Android: "12/3/26, 8:15 p. m. - Ana: hola"   iPhone: "[12/3/26, 8:15:02 p. m.] Ana: hola"
INICIO = re.compile(
    rf"^\[?(?P<fecha>{FECHA}),?\s+(?P<hora>{HORA})(?:\]\s*|\s+-\s+)(?P<resto>.*)$",
    re.IGNORECASE,
)
ENLACE = re.compile(r"(?:https?://|www\.)[^\s<>\"]+", re.IGNORECASE)
TITULO = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
MARCAS = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202c\ufeff"))


def leer_chat(ruta):
    if ruta.suffix.lower() == ".zip":
        with zipfile.ZipFile(ruta) as z:
            textos = [n for n in z.namelist() if n.lower().endswith(".txt")]
            if not textos:
                raise ValueError("El .zip no contiene un chat en .txt.")
            return z.read(textos[0]).decode("utf-8", errors="replace")
    return ruta.read_text(encoding="utf-8", errors="replace")


def limpiar_enlace(url):
    url = url.rstrip(".,;:!?'*_~»”")
    while url.endswith(")") and url.count("(") < url.count(")"):
        url = url[:-1]
    return url if url.lower().startswith("http") else "https://" + url


def extraer(texto):
    """Devuelve los enlaces sin repetir, en orden de aparición."""
    enlaces, fecha, autor = {}, "", ""
    for linea in texto.translate(MARCAS).splitlines():
        m = INICIO.match(linea)
        if m:
            fecha, linea = m["fecha"], m["resto"]
            quien, dos_puntos, mensaje = linea.partition(": ")
            if dos_puntos:
                autor, linea = quien.strip(), mensaje
            else:
                autor = ""
        for hallado in ENLACE.findall(linea):
            url = limpiar_enlace(hallado)
            if url in enlaces:
                enlaces[url]["veces"] += 1
            else:
                enlaces[url] = {"url": url, "titulo": "", "fecha": fecha, "autor": autor, "veces": 1}
    return list(enlaces.values())


def buscar_titulo(url):
    try:
        pedido = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(pedido, timeout=10) as r:
            juego = r.headers.get_content_charset() or "utf-8"
            pagina = r.read(400_000).decode(juego, errors="replace")
        m = TITULO.search(pagina)
        return " ".join(html.unescape(m[1]).split()) if m else ""
    except Exception:
        return ""


def guardar_csv(enlaces, ruta):
    def celda(valor):  # evita que Excel ejecute como fórmula un texto del chat
        return "'" + valor if isinstance(valor, str) and valor[:1] in "=+-@" and valor else valor

    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Título", "Enlace", "Fecha", "Quién lo envió", "Veces"])
        for e in enlaces:
            w.writerow([celda(e[k]) for k in ("titulo", "url", "fecha", "autor", "veces")])


def guardar_html(enlaces, ruta):
    filas = "\n".join(
        '<li><a href="{u}" target="_blank" rel="noopener noreferrer">{t}</a>'
        "<small>{u}</small><small>{d}</small></li>".format(
            u=html.escape(e["url"]),
            t=html.escape(e["titulo"] or e["url"]),
            d=html.escape(" · ".join(filter(None, [
                e["autor"], e["fecha"], f'{e["veces"]} veces' if e["veces"] > 1 else ""]))),
        )
        for e in enlaces
    )
    cuenta = "1 enlace" if len(enlaces) == 1 else f"{len(enlaces)} enlaces"
    ruta.write_text(f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Enlaces del chat</title>
<style>
body{{font:17px/1.5 system-ui,sans-serif;color:#211b1e;max-width:760px;margin:0 auto;padding:28px 18px 60px}}
h1{{color:#9e1838;line-height:1.15;margin:0 0 14px}}
input{{font:inherit;width:100%;box-sizing:border-box;padding:12px 14px;border:1.5px solid #cbb9bd;border-radius:12px}}
ul{{list-style:none;margin:14px 0 0;padding:0}}li{{padding:14px 0;border-bottom:1px solid #e6dadc}}
a{{color:#9e1838;font-weight:600}}small{{display:block;color:#6b575c;overflow-wrap:anywhere}}
</style></head><body>
<h1>{cuenta}</h1>
<input id="b" type="search" placeholder="Buscar por título, dirección o persona" aria-label="Buscar">
<ul>
{filas}
</ul>
<script>
document.getElementById('b').addEventListener('input', e => {{
  const q = e.target.value.toLowerCase();
  document.querySelectorAll('li').forEach(li => li.hidden = !li.textContent.toLowerCase().includes(q));
}});
</script></body></html>
""", encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description="Saca los enlaces de un chat de WhatsApp exportado.")
    p.add_argument("chat", nargs="?", help="archivo .txt o .zip exportado desde WhatsApp")
    p.add_argument("--sin-titulos", action="store_true", help="no visita los enlaces para leer su título")
    args = p.parse_args()
    nombre = args.chat or input("Arrastra aquí el archivo del chat y pulsa Enter: ")
    ruta = Path(nombre.strip().strip("\"'"))
    if not ruta.is_file():
        sys.exit(f"No encuentro el archivo: {ruta}")
    try:
        enlaces = extraer(leer_chat(ruta))
    except (ValueError, zipfile.BadZipFile) as e:
        sys.exit(f"No pude leer el chat: {e}")
    if not enlaces:
        sys.exit("El chat no tiene enlaces.")
    print(f"Enlaces encontrados: {len(enlaces)}")
    if not args.sin_titulos:
        print("Buscando los títulos...")
        with ThreadPoolExecutor(8) as grupo:
            for e, titulo in zip(enlaces, grupo.map(buscar_titulo, [e["url"] for e in enlaces])):
                e["titulo"] = titulo
    guardar_csv(enlaces, ruta.with_name("enlaces.csv"))
    guardar_html(enlaces, ruta.with_name("enlaces.html"))
    print(f"Listo: enlaces.html y enlaces.csv en {ruta.resolve().parent}")


if __name__ == "__main__":
    main()
