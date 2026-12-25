"""Recorre un sitio web y entrega todas sus direcciones en Excel y en un mapa del sitio.

Uso:
    python rastreador_urls.py                      abre una ventana
    python rastreador_urls.py https://ejemplo.com  trabaja en la terminal

Crea una carpeta con urls.xlsx y sitemap.xml.
Solo usa la biblioteca estándar de Python 3.8 o superior.
Respeta el archivo robots.txt del sitio y hace una pausa entre visitas.
"""
import argparse
import datetime
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import urllib.robotparser
import zipfile
from collections import deque
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urldefrag, urljoin, urlsplit, urlunsplit
from xml.sax.saxutils import escape

AGENTE = "RastreadorURLs/1.0"
MAX_BYTES = 3_000_000
ARCHIVOS = re.compile(
    r"\.(?:jpe?g|png|gif|webp|avif|svg|ico|bmp|tiff?|css|js|json|xml|rss|pdf|docx?|xlsx?|pptx?|zip|rar|7z|gz"
    r"|mp[34]|m4[av]|wav|ogg|webm|mov|avi|woff2?|ttf|eot|exe|msi|dmg|apk)$", re.IGNORECASE)
COLUMNAS = ["Dirección", "Estado", "Título", "Descripción", "H1", "Palabras", "Indexable",
            "Canónica", "Profundidad", "Encontrada en", "Nota"]


class Pagina(HTMLParser):
    """Lee los enlaces y los datos de SEO de una página."""

    OCULTAS = {"script", "style", "noscript", "template", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.enlaces, self.base = [], ""
        self.titulo = self.descripcion = self.h1 = self.canonica = self.robots = ""
        self.palabras = 0
        self._en_titulo = self._en_h1 = False
        self._hay_titulo = self._hay_h1 = False
        self._ocultas = 0

    def handle_starttag(self, etiqueta, atributos):
        a = {k: v or "" for k, v in atributos}
        if etiqueta in self.OCULTAS:
            self._ocultas += 1
        elif etiqueta in ("a", "area") and a.get("href"):
            self.enlaces.append((a["href"], "nofollow" in a.get("rel", "").lower().split()))
        elif etiqueta == "base" and a.get("href") and not self.base:
            self.base = a["href"]
        elif etiqueta == "title" and not self._hay_titulo and not self._ocultas:
            self._en_titulo = self._hay_titulo = True
        elif etiqueta == "h1" and not self._hay_h1:
            self._en_h1 = self._hay_h1 = True
        elif etiqueta == "meta":
            nombre = a.get("name", "").lower()
            if nombre == "description":
                self.descripcion = a.get("content", "").strip()
            elif nombre == "robots":
                self.robots = a.get("content", "").lower()
        elif etiqueta == "link" and "canonical" in a.get("rel", "").lower().split():
            self.canonica = a.get("href", "").strip()

    def handle_startendtag(self, etiqueta, atributos):
        if etiqueta not in self.OCULTAS:
            self.handle_starttag(etiqueta, atributos)

    def handle_endtag(self, etiqueta):
        if etiqueta in self.OCULTAS:
            self._ocultas = max(0, self._ocultas - 1)
        elif etiqueta == "title":
            self._en_titulo = False
        elif etiqueta == "h1":
            self._en_h1 = False

    def handle_data(self, texto):
        if self._ocultas:
            return
        if self._en_titulo:
            self.titulo += texto
            return
        if self._en_h1:
            self.h1 += texto
        self.palabras += len(texto.split())


def normalizar(url):
    """Une las distintas formas de escribir una misma dirección. Devuelve '' si no es web."""
    try:
        p = urlsplit(urldefrag(url.strip())[0])
        if p.scheme.lower() not in ("http", "https") or not p.hostname:
            return ""
        host = p.hostname.lower().encode("idna").decode("ascii")
        if p.port and p.port != {"http": 80, "https": 443}[p.scheme.lower()]:
            host += f":{p.port}"
    except (ValueError, UnicodeError):
        return ""
    ruta = quote(p.path or "/", safe="/%:@!$&'()*+,;=~-._")
    consulta = quote(p.query, safe="=&%:@!$'()*+,;/?~-._[]")
    return urlunsplit((p.scheme.lower(), host, ruta, consulta, ""))


def mismo_sitio(url, host):
    def limpio(h):
        return h[4:] if h.startswith("www.") else h
    return limpio(urlsplit(url).netloc) == limpio(host)


def limpio(texto):
    return " ".join(texto.split())


class Rastreador:
    def __init__(self, inicio, maximo=500, pausa=0.5, con_parametros=False, avisar=print):
        inicio = inicio.strip()
        if "://" not in inicio:
            inicio = "https://" + inicio
        self.inicio = normalizar(inicio)
        if not self.inicio:
            raise ValueError("La dirección no es válida. Ejemplo: https://ejemplo.com")
        self.host = urlsplit(self.inicio).netloc
        self.maximo, self.pausa = maximo, pausa
        self.con_parametros, self.avisar = con_parametros, avisar
        self.detener = threading.Event()
        self.filas, self.pendientes = [], 0
        self.robots = None

    def pedir(self, url):
        pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "text/html,*/*;q=0.5"})
        return urllib.request.urlopen(pedido, timeout=20)

    def leer_robots(self):
        """Como los buscadores: sin robots.txt se puede visitar todo; si el servidor falla, nada."""
        self.robots = urllib.robotparser.RobotFileParser()
        p = urlsplit(self.inicio)
        try:
            with self.pedir(f"{p.scheme}://{p.netloc}/robots.txt") as r:
                self.robots.parse(r.read(500_000).decode("utf-8", errors="replace").splitlines())
        except urllib.error.HTTPError as e:
            if e.code >= 500:
                raise ValueError(f"El sitio no pudo entregar su robots.txt (error {e.code}). Inténtalo más tarde.")
            self.robots.parse([])
        except (OSError, ValueError) as e:
            raise ValueError(f"No pude abrir el sitio: {getattr(e, 'reason', e)}")
        demora = self.robots.crawl_delay(AGENTE)
        if demora:
            self.pausa = max(self.pausa, min(float(demora), 30))

    def visitar(self, url, profundidad, origen):
        fila = dict.fromkeys(COLUMNAS, "")
        fila.update({"Dirección": url, "Profundidad": profundidad, "Encontrada en": origen, "Indexable": "No"})
        enlaces = []
        try:
            with self.pedir(url) as r:
                final = normalizar(r.geturl())
                fila["Estado"] = r.status
                if final != url:
                    fila["Estado"] = "Redirige"
                    fila["Nota"] = "Lleva a " + final
                    if mismo_sitio(final, self.host):
                        enlaces.append(final)
                    return fila, enlaces
                if r.headers.get_content_type() not in ("text/html", "application/xhtml+xml"):
                    fila["Nota"] = "No es una página: " + r.headers.get_content_type()
                    return fila, enlaces
                cuerpo = r.read(MAX_BYTES)
                juego = r.headers.get_content_charset()
                cabecera = (r.headers.get("X-Robots-Tag") or "").lower()
        except urllib.error.HTTPError as e:
            fila["Estado"] = e.code
            fila["Nota"] = "Enlace roto" if e.code in (404, 410) else "El sitio respondió con un error"
            return fila, enlaces
        except Exception as e:
            fila["Estado"] = "Sin respuesta"
            fila["Nota"] = limpio(str(getattr(e, "reason", e)))[:200]
            return fila, enlaces
        if not juego:
            m = re.search(rb"charset=[\"']?([\w-]+)", cuerpo[:3000], re.IGNORECASE)
            juego = m[1].decode("ascii") if m else "utf-8"
        try:
            texto = cuerpo.decode(juego, errors="replace")
        except LookupError:
            texto = cuerpo.decode("utf-8", errors="replace")
        pagina = Pagina()
        pagina.feed(texto)
        pagina.close()
        canonica = normalizar(urljoin(url, pagina.canonica)) if pagina.canonica else ""
        directivas = pagina.robots + " " + cabecera
        bloqueada = "noindex" in directivas or "none" in re.split(r"[\s,]+", directivas)
        fila.update({"Título": limpio(pagina.titulo), "Descripción": limpio(pagina.descripcion),
                     "H1": limpio(pagina.h1), "Palabras": pagina.palabras, "Canónica": canonica,
                     "Indexable": "Sí" if not bloqueada and canonica in ("", url) else "No"})
        if bloqueada:
            fila["Nota"] = "Pide no aparecer en buscadores (noindex)"
        elif canonica not in ("", url):
            fila["Nota"] = "Su versión principal es otra (canónica)"
        if "nofollow" not in directivas and "none" not in re.split(r"[\s,]+", directivas):
            base = urljoin(url, pagina.base)
            for destino, nofollow in pagina.enlaces:
                if nofollow:
                    continue
                try:
                    enlaces.append(normalizar(urljoin(base, destino)))
                except ValueError:
                    pass
        return fila, enlaces

    def aceptar(self, url):
        return bool(url) and mismo_sitio(url, self.host) and not ARCHIVOS.search(urlsplit(url).path) \
            and (self.con_parametros or not urlsplit(url).query)

    def recorrer(self):
        self.leer_robots()
        cola, vistas = deque([(self.inicio, 0, "")]), {self.inicio}
        while cola and len(self.filas) < self.maximo and not self.detener.is_set():
            url, profundidad, origen = cola.popleft()
            if not self.robots.can_fetch(AGENTE, url):
                fila = dict.fromkeys(COLUMNAS, "")
                fila.update({"Dirección": url, "Estado": "No visitada", "Indexable": "No", "Profundidad": profundidad,
                             "Encontrada en": origen, "Nota": "El robots.txt del sitio pide no visitarla"})
                self.filas.append(fila)
                continue
            self.avisar(f"{len(self.filas) + 1}. {url}")
            fila, enlaces = self.visitar(url, profundidad, origen)
            self.filas.append(fila)
            for enlace in enlaces:
                if enlace not in vistas and self.aceptar(enlace):
                    vistas.add(enlace)
                    cola.append((enlace, profundidad + 1, url))
            if cola:
                self.detener.wait(self.pausa)
        self.pendientes = len(cola)
        return self.filas


def letra(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def guardar_excel(filas, ruta):
    """Escribe un .xlsx sin programas adicionales. Todo texto va como texto, nunca como fórmula."""
    invalidos = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")

    def celda(valor, col, fila, estilo=0):
        ref = f'r="{letra(col)}{fila}"' + (f' s="{estilo}"' if estilo else "")
        if isinstance(valor, int):
            return f"<c {ref}><v>{valor}</v></c>"
        texto = escape(invalidos.sub("", str(valor))[:32000])
        return f'<c {ref} t="inlineStr"><is><t xml:space="preserve">{texto}</t></is></c>' if texto else ""

    datos = ["<row r=\"1\">" + "".join(celda(c, i, 1, 1) for i, c in enumerate(COLUMNAS, 1)) + "</row>"]
    for n, f in enumerate(filas, 2):
        datos.append(f'<row r="{n}">' + "".join(celda(f[c], i, n) for i, c in enumerate(COLUMNAS, 1)) + "</row>")
    anchos = [60, 12, 45, 55, 40, 10, 11, 40, 12, 45, 45]
    cols = "".join(f'<col min="{i}" max="{i}" width="{a}" customWidth="1"/>' for i, a in enumerate(anchos, 1))
    rango = f"A1:{letra(len(COLUMNAS))}{len(filas) + 1}"
    m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pq = "http://schemas.openxmlformats.org/package/2006"
    ct = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    x = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    partes = {
        "[Content_Types].xml": f'{x}<Types xmlns="{pq}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="{ct}.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{ct}.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="{ct}.styles+xml"/></Types>',
        "_rels/.rels": f'{x}<Relationships xmlns="{pq}/relationships"><Relationship Id="rId1" Type="{r}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'{x}<workbook xmlns="{m}" xmlns:r="{r}"><sheets><sheet name="URLs" sheetId="1" r:id="rId1"/></sheets><definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">URLs!$A$1:${letra(len(COLUMNAS))}${len(filas) + 1}</definedName></definedNames></workbook>',
        "xl/_rels/workbook.xml.rels": f'{x}<Relationships xmlns="{pq}/relationships"><Relationship Id="rId1" Type="{r}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="{r}/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": f'{x}<styleSheet xmlns="{m}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF9E1838"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>',
        "xl/worksheets/sheet1.xml": f'{x}<worksheet xmlns="{m}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>{cols}</cols><sheetData>{"".join(datos)}</sheetData><autoFilter ref="{rango}"/></worksheet>',
    }
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, contenido in partes.items():
            z.writestr(nombre, contenido)


def guardar_mapa(filas, ruta):
    """Solo entran páginas que responden bien y que los buscadores pueden indexar."""
    urls = [f["Dirección"] for f in filas if f["Estado"] == 200 and f["Indexable"] == "Sí"][:50_000]
    cuerpo = "".join(f"  <url><loc>{escape(u)}</loc></url>\n" for u in urls)
    ruta.write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                    f"{cuerpo}</urlset>\n", encoding="utf-8")
    return len(urls)


def guardar(rastreador, destino):
    hora = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    sitio = re.sub(r"[^\w.-]", "_", rastreador.host)
    carpeta = Path(destino) / f"{sitio}_{hora}"
    carpeta.mkdir(parents=True)
    guardar_excel(rastreador.filas, carpeta / "urls.xlsx")
    en_mapa = guardar_mapa(rastreador.filas, carpeta / "sitemap.xml")
    rotos = sum(f["Nota"] == "Enlace roto" for f in rastreador.filas)
    resumen = f"{len(rastreador.filas)} direcciones, {en_mapa} en el mapa del sitio, enlaces rotos: {rotos}."
    if rastreador.pendientes:
        resumen += f" Quedaron {rastreador.pendientes} o más sin visitar."
    return carpeta, resumen


def ventana():
    import queue
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    raiz = tk.Tk()
    raiz.title("Rastreador de URLs")
    raiz.minsize(640, 460)
    marco = ttk.Frame(raiz, padding=18)
    marco.pack(fill="both", expand=True)
    marco.columnconfigure(1, weight=1)
    marco.rowconfigure(5, weight=1)
    direccion, maximo = tk.StringVar(), tk.StringVar(value="500")
    parametros, destino = tk.BooleanVar(), tk.StringVar(value=str(Path.home()))
    estado = tk.StringVar(value="Escribe la dirección de un sitio tuyo o que tengas permiso de revisar.")

    ttk.Label(marco, text="Sitio web").grid(row=0, column=0, sticky="w", pady=4)
    entrada = ttk.Entry(marco, textvariable=direccion)
    entrada.grid(row=0, column=1, columnspan=2, sticky="ew", padx=(10, 0))
    ttk.Label(marco, text="Máximo de páginas").grid(row=1, column=0, sticky="w", pady=4)
    ttk.Entry(marco, textvariable=maximo, width=8).grid(row=1, column=1, sticky="w", padx=(10, 0))
    ttk.Label(marco, text="Guardar en").grid(row=2, column=0, sticky="w", pady=4)
    ttk.Entry(marco, textvariable=destino).grid(row=2, column=1, sticky="ew", padx=10)
    ttk.Button(marco, text="Elegir...",
               command=lambda: destino.set(filedialog.askdirectory(initialdir=destino.get()) or destino.get())
               ).grid(row=2, column=2)
    ttk.Checkbutton(marco, text="Incluir direcciones con parámetros (?pagina=2)", variable=parametros
                    ).grid(row=3, column=1, columnspan=2, sticky="w", padx=(10, 0), pady=4)
    boton = ttk.Button(marco, text="Rastrear")
    boton.grid(row=4, column=1, sticky="w", padx=(10, 0), pady=8)
    lista = tk.Listbox(marco, activestyle="none")
    lista.grid(row=5, column=0, columnspan=3, sticky="nsew")
    barra = ttk.Scrollbar(marco, command=lista.yview)
    barra.grid(row=5, column=3, sticky="ns")
    lista.config(yscrollcommand=barra.set)
    ttk.Label(marco, textvariable=estado, wraplength=600).grid(row=6, column=0, columnspan=3, sticky="w", pady=(10, 0))

    mensajes, actual = queue.Queue(), {"r": None}

    def trabajar(r, carpeta):
        try:
            r.recorrer()
            ruta, resumen = guardar(r, carpeta)
            mensajes.put(("fin", f"{resumen}\nGuardado en {ruta}"))
        except Exception as e:
            mensajes.put(("error", str(e)))

    def pulsar():
        if actual["r"]:
            actual["r"].detener.set()
            estado.set("Deteniendo y guardando lo encontrado...")
            return
        try:
            if not maximo.get().isdigit() or int(maximo.get()) < 1:
                raise ValueError("El máximo de páginas debe ser un número mayor que cero.")
            r = Rastreador(direccion.get(), int(maximo.get()), con_parametros=parametros.get(),
                           avisar=lambda t: mensajes.put(("linea", t)))
        except ValueError as e:
            messagebox.showerror("Revisa los datos", str(e))
            return
        actual["r"] = r
        lista.delete(0, "end")
        boton.config(text="Detener")
        estado.set("Recorriendo el sitio...")
        threading.Thread(target=trabajar, args=(r, destino.get()), daemon=True).start()

    def revisar():
        while not mensajes.empty():
            tipo, texto = mensajes.get()
            if tipo == "linea":
                lista.insert("end", texto)
                lista.see("end")
            else:
                actual["r"] = None
                boton.config(text="Rastrear")
                estado.set(texto)
        raiz.after(150, revisar)

    boton.config(command=pulsar)
    entrada.bind("<Return>", lambda _: None if actual["r"] else pulsar())
    entrada.focus()
    revisar()
    raiz.mainloop()


def main():
    p = argparse.ArgumentParser(description="Recorre un sitio y entrega sus direcciones en Excel y sitemap.xml.")
    p.add_argument("sitio", nargs="?", help="dirección del sitio; sin ella se abre la ventana")
    p.add_argument("--maximo", type=int, default=500, help="máximo de páginas (500)")
    p.add_argument("--pausa", type=float, default=0.5, help="segundos entre visitas (0.5)")
    p.add_argument("--con-parametros", action="store_true", help="incluye direcciones con ?parametros")
    p.add_argument("--carpeta", default=".", help="dónde guardar los resultados")
    a = p.parse_args()
    if not a.sitio:
        try:
            return ventana()
        except ImportError:
            a.sitio = input("Dirección del sitio: ")
    try:
        r = Rastreador(a.sitio, max(1, a.maximo), max(0, a.pausa), a.con_parametros)
        try:
            r.recorrer()
        except KeyboardInterrupt:
            print("\nDetenido. Guardo lo encontrado.")
        carpeta, resumen = guardar(r, a.carpeta)
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    print(f"\n{resumen}\nGuardado en {carpeta.resolve()}")


if __name__ == "__main__":
    main()
