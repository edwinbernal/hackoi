# Enlaces de WhatsApp

Saca todos los enlaces de un chat exportado y arma un directorio con buscador.

## Antes de empezar

Instala Python 3.8 o superior desde https://www.python.org/downloads/. No necesita nada más.

## Uso

1. En WhatsApp, abre el chat y busca **Exportar chat**. Elige **Sin archivos**.
2. Pasa el archivo `.txt` o `.zip` al computador, a una carpeta aparte.
3. Abre una terminal en la carpeta del programa y escribe:

   ```
   python enlaces_whatsapp.py "Chat de WhatsApp.txt"
   ```

   En Mac o Linux, usa `python3`.

Aparecen dos archivos junto al chat: `enlaces.html`, para leer y buscar, y `enlaces.csv`, para Excel.
Si ya existían, se reemplazan.

## Privacidad

El chat no se sube a ningún lado. Para leer el título de cada página, el programa visita los enlaces.
Si prefieres que no se conecte a internet, agrega `--sin-titulos`.

Los resultados incluyen el nombre de quien envió cada enlace. Revísalos antes de compartirlos.
