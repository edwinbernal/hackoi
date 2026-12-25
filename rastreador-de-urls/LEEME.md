# Rastreador de URLs

Recorre un sitio web y entrega dos archivos:

- `urls.xlsx`: cada dirección con su estado, título, descripción, H1, palabras, si los buscadores pueden indexarla y en qué página se encontró.
- `sitemap.xml`: el mapa del sitio para Google Search Console, solo con las páginas que responden bien y se pueden indexar.

## Qué necesitas

Windows, Mac o Linux con Python 3.8 o superior, gratis en https://www.python.org/downloads/. En Windows marca "Add Python to PATH" al instalarlo. No requiere nada más.

## Cómo se usa

1. Descomprime la carpeta.
2. Doble clic en `rastreador_urls.py`. Si no abre, escribe en la terminal: `python rastreador_urls.py`
3. Escribe la dirección del sitio y pulsa Rastrear. Detener guarda lo encontrado hasta ese momento.

También funciona sin ventana: `python rastreador_urls.py https://ejemplo.com --maximo 1000`

## Qué debes saber

- Úsalo en sitios tuyos o que tengas permiso de revisar.
- Respeta el `robots.txt` del sitio y espera medio segundo entre visitas.
- Revisa hasta 500 páginas; puedes cambiar ese máximo.
- No ve los enlaces que una página crea con JavaScript ni entra a zonas con contraseña.
- Omite las direcciones con parámetros (`?pagina=2`) salvo que marques la opción.
- No envía datos a ningún servicio: solo visita el sitio que escribes.

Uso libre y gratuito. Contacto: https://hackoi.com/proyectos/
