# Convenciones de desarrollo

- Python 3.12 o posterior.
- Usa Ruff para lint y formato, mypy en modo estricto y pytest para tests.
- Añade anotaciones de tipos a todo el código Python nuevo.
- Valida la configuración al cargarla; no ocultes errores de YAML ni de validación.
- Mantén los cambios organizados por hitos y ejecuta los tests del hito antes de avanzar.
- No publiques resúmenes sin citas verificadas y respeta las reglas de rastreo responsable.
- Todo el texto visible de la interfaz debe estar en español.

## Flujo entre dispositivos (VS Code + GitHub)

- El proyecto vive en un repo de GitHub. Si aún no tiene `.git` o remoto `origin`, ejecuta primero en la raíz: `powershell -ExecutionPolicy Bypass -File "$HOME\.claude\skills\nuevo-proyecto\scripts\init-project.ps1" -Name boje-agent -Visibility private` (o la copia en `C:\dev\claude-setup\skills\nuevo-proyecto\scripts\`).
- Al empezar: `git pull` y lee `NOTAS.md` si existe (notas desde la app del móvil); marca con `[x]` las que atiendas.
- Al terminar cada hito o la sesión: actualiza **Estado**, commit y push (la app del móvil solo ve lo que está en GitHub).
- Si te bloquea algo que necesita al usuario (arrancar Docker, una clave, una decisión), anótalo en **Estado** y haz push antes de parar.
- Nunca subas secretos (`.env` ignorado). `docker compose up` se valida también en GitHub Actions.
- Los PDFs de prueba (BOE/BOJA) se guardan en `backend/tests/fixtures/`: las sesiones en la nube no pueden descargarlos.

## Estado

- **Hito actual:** M0 — Esqueleto.
- **Hecho:** estructura, config YAML validada, `/api/health`, 4 tests + Ruff + mypy en verde, web Next.js compila.
- **Siguiente paso:** verificar `docker compose up --build` y que `/api/health` responde 200; crear repo en GitHub y commit de M0; empezar M1.
- **Bloqueos / pendiente del usuario:** arrancar Docker Desktop; crear el repo en GitHub (no hay `.git` todavía).
- **Última actualización:** 2026-12-11.
