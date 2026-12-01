# Compila HuellaControl para Windows: instalador y/o .exe portable.
#
#   powershell -ExecutionPolicy Bypass -File build_windows.ps1                       # los dos
#   powershell -ExecutionPolicy Bypass -File build_windows.ps1 -Formato instalador   # solo el instalador
#   powershell -ExecutionPolicy Bypass -File build_windows.ps1 -Formato portable     # solo el .exe portable
#
# Usa `flet pack` (PyInstaller + el cliente de escritorio de Flet): no hace falta Visual Studio.
# Requisitos (una sola vez):
#   uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
#   winget install JRSoftware.InnoSetup        (para el instalador)
# Sale en dist\:
#   HuellaControl-<versión>-instalador.exe   se instala en %LOCALAPPDATA%\Programs\HuellaControl con accesos
#                                            directos, inicio con Windows (opcional) y desinstalador.
#   HuellaControl-<versión>.exe              portable: un solo archivo que se descomprime cada vez que se abre.
# El lector ZKTeco necesita su controlador en cada PC (ZKFinger SDK: setup.exe). No se empaqueta con el programa.

param([ValidateSet("ambos", "instalador", "portable")][string]$Formato = "ambos")

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$raiz = $PSScriptRoot
$env:PYTHONUTF8 = "1"
$python = "$raiz\.venv\Scripts\python.exe"

$version = (Select-String -Path "$raiz\src\nucleo\config.py" -Pattern '^APP_VERSION = "(.+)"').Matches[0].Groups[1].Value
$editor = (Select-String -Path "$raiz\src\nucleo\config.py" -Pattern '^EDITOR = "(.+)"').Matches[0].Groups[1].Value
Write-Host "== HuellaControl $version para Windows ($Formato) ==" -ForegroundColor Cyan

# 0. Las pruebas tienen que pasar antes de compilar.
& $python -m pytest -q "$raiz\tests" | Out-Host
if ($LASTEXITCODE -ne 0) { throw "Hay pruebas que fallan: no se compila." }

$iscc = $null
if ($Formato -ne "portable") {
    $iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
              "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw "Falta Inno Setup 6 para el instalador: winget install JRSoftware.InnoSetup" }
}

# flet pack borra build y dist de donde se ejecuta: se trabaja en una carpeta aparte.
$trabajo = "$raiz\build\windows"
Remove-Item -Recurse -Force $trabajo -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $trabajo | Out-Null
New-Item -ItemType Directory -Force "$raiz\dist" | Out-Null
Set-Location $trabajo

# 1. Ícono e imágenes del asistente de instalación.
if (-not (Test-Path "$raiz\src\assets\icon.ico")) { & $python "$raiz\arte\generar_icono.py" | Out-Host }
& $python "$raiz\instalador\imagenes.py" "$trabajo\imagenes" | Out-Host
if ($LASTEXITCODE -ne 0) { throw "No se pudieron dibujar las imagenes del instalador." }

function Empaquetar([string]$destino, [bool]$carpeta) {
    $arranque = "import os, sys; os.environ.pop('PYTHONHOME', None); sys.argv[0] = 'flet'; " +
                "from flet.cli import main; sys.exit(main())"
    $argumentos = @("pack", "$raiz\src\main.py", "--yes", "--name", "HuellaControl", "--icon", "$raiz\src\assets\icon.ico",
                    "--add-data", "$raiz\src\assets;assets", "--distpath", $destino,
                    "--product-name", "HuellaControl", "--file-description", "HuellaControl - Control de asistencia",
                    "--product-version", $version, "--file-version", "$version.0",
                    "--company-name", $editor, "--copyright", "(c) 2026 $editor")
    if ($carpeta) { $argumentos += "--onedir" }
    $argumentos += "--"
    $argumentos += @("--paths", "$raiz\src", "--collect-data", "fpdf")
    # Lo que solo sirve para desarrollar y probar (servidor web de Flet, pruebas): menos peso.
    foreach ($modulo in "flet_web", "fastapi", "uvicorn", "starlette", "pydantic", "pydantic_core", "watchfiles",
                        "playwright", "pytest", "_pytest", "tkinter") {
        $argumentos += @("--exclude-module", $modulo)
    }
    & $python -c $arranque @argumentos | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "flet pack fallo (codigo $LASTEXITCODE)." }
}

function Mostrar([string]$ruta) {
    Write-Host ("   {0} lista ({1:N1} MB)" -f (Split-Path $ruta -Leaf), ((Get-Item $ruta).Length / 1MB)) -ForegroundColor Green
}

if ($Formato -ne "instalador") {
    Write-Host "-- Portable (un solo archivo)" -ForegroundColor Cyan
    Empaquetar "salida" $false
    $exe = "$trabajo\salida\HuellaControl.exe"
    if (-not (Test-Path $exe)) { throw "No se encontro $exe." }
    $destino = "$raiz\dist\HuellaControl-$version.exe"
    Copy-Item $exe $destino -Force
    Mostrar $destino
}

if ($Formato -ne "portable") {
    Write-Host "-- Instalador" -ForegroundColor Cyan
    Empaquetar "carpeta" $true
    $carpeta = "$trabajo\carpeta\HuellaControl"
    if (-not (Test-Path "$carpeta\HuellaControl.exe")) { throw "No se encontro $carpeta\HuellaControl.exe." }
    $definiciones = @("/DVersion=$version", "/DCarpeta=$carpeta", "/DSalida=$raiz\dist", "/DEditor=$editor",
                      "/DIcono=$raiz\src\assets\icon.ico", "/DImagenGrande=$trabajo\imagenes\asistente.png",
                      "/DImagenChica=$trabajo\imagenes\asistente-chica.png")
    & $iscc /Q @definiciones "$raiz\instalador\HuellaControl.iss" | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup fallo (codigo $LASTEXITCODE)." }
    Mostrar "$raiz\dist\HuellaControl-$version-instalador.exe"
}

Set-Location $raiz
Write-Host "Listo: carpeta dist\" -ForegroundColor Green
