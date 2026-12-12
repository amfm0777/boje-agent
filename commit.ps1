param(
    # Mensaje del commit. Si no lo pasas, PowerShell te lo pedirá.
    [Parameter(Mandatory = $true, Position = 0)]
    [string] $Message,

    [Parameter(Mandatory = $false)]
    [string] $Branch = 'main',

    # Solo hace commit, sin subir a GitHub.
    [switch] $NoPush
)

# Commit y push a GitHub, sin pasar tests (para eso usa publish.ps1).
#   .\commit.ps1 "Describe el cambio"
#   .\commit.ps1 "WIP" -NoPush

# Continue: git escribe avisos en stderr; los fallos se detectan con $LASTEXITCODE.
$ErrorActionPreference = 'Continue'
Set-Location $PSScriptRoot

function Stop-Si-Falla([string] $Paso) {
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Falló: $Paso." -ForegroundColor Red
        exit 1
    }
}

if (-not (Test-Path .git)) {
    Write-Host 'No hay repositorio Git. Ejecuta primero init-project.ps1 (ver CLAUDE.md).' -ForegroundColor Red
    exit 1
}

if (-not $NoPush) {
    Write-Host '== Traer cambios remotos ==' -ForegroundColor Cyan
    git pull --rebase --autostash origin $Branch
    Stop-Si-Falla 'git pull (resuelve los conflictos y vuelve a ejecutar)'
}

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
    Write-Host 'No hay cambios nuevos que commitear.'
}
else {
    Write-Host '== Cambios ==' -ForegroundColor Cyan
    git status --short
    git commit -q -m $Message
    Stop-Si-Falla 'git commit'
    Write-Host "Commit: $(git log -1 --format='%h %s')" -ForegroundColor Green
}

if ($NoPush) { exit 0 }

Write-Host "== Subir a $Branch ==" -ForegroundColor Cyan
git push -u origin $Branch
Stop-Si-Falla 'git push'

$repo = gh repo view --json nameWithOwner -q .nameWithOwner 2>$null
Write-Host ''
Write-Host 'Subido a GitHub.' -ForegroundColor Green
if ($repo) {
    Write-Host "Repo: https://github.com/$repo"
    Write-Host "CI:   https://github.com/$repo/actions"
}
