param(
    [Parameter(Mandatory = $false)]
    [string] $CommitMessage = 'Actualización de la web',

    [Parameter(Mandatory = $false)]
    [string] $Branch = 'main',

    # Omite tests, lint y build (no recomendado).
    [switch] $SkipChecks
)

# Publica BOE·BOJA Claro: comprueba, hace commit y sube a GitHub.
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

if (-not (Test-Path .git)) {
    Write-Host 'No hay repositorio Git. Ejecuta primero init-project.ps1 (ver CLAUDE.md).' -ForegroundColor Red
    exit 1
}

Invoke-Paso 'Traer cambios remotos' { git pull --rebase --autostash origin $Branch }

if (-not $SkipChecks) {
    Push-Location backend
    try {
        Invoke-Paso 'Ruff' { python -m ruff check . }
        Invoke-Paso 'Formato' { python -m ruff format --check . }
        Invoke-Paso 'mypy' { python -m mypy . }
        Invoke-Paso 'Tests' { python -m pytest -q -m 'not llm' }
    }
    finally { Pop-Location }

    Push-Location web
    try {
        if (-not (Test-Path node_modules)) { Invoke-Paso 'Dependencias web' { npm ci } }
        Invoke-Paso 'Build de la web' { npm run build }
    }
    finally { Pop-Location }
}

Write-Host 'Añadiendo cambios...'
git add -A

$secretos = git diff --cached --name-only | Where-Object { $_ -match '(^|/)\.env$|client_secret.*\.json$|\.pem$|\.key$' }
if ($secretos) {
    git reset -q
    Write-Host "Hay ficheros con posibles secretos preparados: $($secretos -join ', ')" -ForegroundColor Red
    Write-Host 'Añádelos a .gitignore y vuelve a ejecutar.' -ForegroundColor Red
    exit 1
}

git diff --cached --quiet
if ($LASTEXITCODE -eq 0) {
    Write-Host 'No hay cambios nuevos que commitear; se sube lo pendiente.'
}
else {
    Invoke-Paso "Commit: $CommitMessage" { git commit -q -m $CommitMessage }
}

Invoke-Paso "Subir a $Branch" { git push -u origin $Branch }

$repo = gh repo view --json nameWithOwner -q .nameWithOwner 2>$null
Write-Host ''
Write-Host 'Publicación completada.' -ForegroundColor Green
if ($repo) {
    Write-Host "Repo: https://github.com/$repo"
    Write-Host "CI:   https://github.com/$repo/actions"
}
Write-Host 'Cloudflare Pages desplegará la web en unos minutos.'
