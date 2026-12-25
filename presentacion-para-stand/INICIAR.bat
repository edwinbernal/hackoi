@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Buscando imagenes y videos...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0generar_lista.ps1"

set "RUTA=%~dp0index.html"
set "URL=file:///%RUTA:\=/%"

set "NAV="
for %%P in ("%ProgramFiles%\Google\Chrome\Application\chrome.exe" "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" "%LocalAppData%\Google\Chrome\Application\chrome.exe" "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe") do (
  if not defined NAV if exist %%P set "NAV=%%~P"
)

if not defined NAV (
  echo No encontre Chrome ni Edge. Abriendo con el navegador predeterminado...
  start "" "%RUTA%"
  exit /b
)

rem Pantalla completa (kiosco) y sonido permitido sin clic. Para salir: Alt+F4
start "" "%NAV%" --kiosk --autoplay-policy=no-user-gesture-required --allow-file-access-from-files --no-first-run --disable-session-crashed-bubble --user-data-dir="%TEMP%\presentacion-stand" "%URL%"
