param(
    [Parameter(Mandatory = $false, Position = 0)]
    [string] $CommitMessage = 'Actualización de la web',

    [Parameter(Mandatory = $false)]
    [string] $Branch = 'main',

    # Omite tests, lint y build (no recomendado; equivale a commit.ps1).
    [switch] $SkipChecks
)

# Publica BOE·BOJA Claro: comprueba y después hace commit y push con commit.ps1.
# Cloudflare Pages despliega la web al detectar el push (igual que webAmparo).
# Configuración de Cloudflare Pages:
#   Root directory: web   Build command: npm run build   Output directory: out
#   Variable: NODE_VERSION=22

# Continue: git escribe avisos en stderr; los fallos se detectan con $LASTEXITCODE.
$ErrorActionPreference = 'Continue'
Set-Location $PSScriptRoot

function Invoke-Paso([string] $Nombre, [scriptblock] $Accion) {
    Write-Host "== $Nombre ==" -ForegroundColor Cyan
    & $Accion
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Falló: $Nombre. No se publica nada." -ForegroundColor Red
        exit 1
    }
}

if (-not $SkipChecks) {
    # Python del entorno virtual del proyecto si existe (rutas cortas en Windows).
    $venv = Join-Path $PSScriptRoot 'backend\.venv\Scripts\python.exe'
    $py = if (Test-Path $venv) { $venv } else { 'python' }

    Push-Location backend
    try {
        Invoke-Paso 'Ruff' { & $py -m ruff check . }
        Invoke-Paso 'Formato' { & $py -m ruff format --check . }
        Invoke-Paso 'mypy' { & $py -m mypy . }
        Invoke-Paso 'Tests' { & $py -m pytest -q -m 'not llm and not network' }
    }
    finally { Pop-Location }

    Push-Location web
    try {
        if (-not (Test-Path node_modules)) { Invoke-Paso 'Dependencias web' { npm ci } }
        Invoke-Paso 'Build de la web' { npm run build }
    }
    finally { Pop-Location }
}

& (Join-Path $PSScriptRoot 'commit.ps1') -Message $CommitMessage -Branch $Branch
if ($LASTEXITCODE -ne 0) { exit 1 }
Write-Host 'Cloudflare Pages desplegará la web en unos minutos.'
