# Genera lista.js con todas las imagenes y videos de esta carpeta (y sus subcarpetas).
$ErrorActionPreference = 'Stop'
$base = Split-Path -Parent $MyInvocation.MyCommand.Path
$ext = '.jpg','.jpeg','.jfif','.heic','.heif','.png','.gif','.webp','.bmp','.avif','.svg','.mp4','.webm','.m4v','.mov','.mp3','.m4a','.aac','.ogg','.oga','.wav','.flac','.opus'
$files = Get-ChildItem -LiteralPath $base -Recurse -File |
  Where-Object { ($ext -contains $_.Extension.ToLower()) -and ($_.FullName.Substring($base.Length) -notmatch '\\\.') } |
  Sort-Object FullName
$names = @($files | ForEach-Object { $_.FullName.Substring($base.Length).TrimStart('\').Replace('\','/') })
$json = ConvertTo-Json -InputObject $names -Compress
if (-not $json) { $json = '[]' }
$utf8 = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText((Join-Path $base 'lista.js'), "window.MEDIA_LIST = $json;", $utf8)
Write-Host "$($names.Count) archivos encontrados."
