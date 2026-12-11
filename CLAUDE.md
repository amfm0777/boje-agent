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

- **Hito actual:** M1 — Ingesta puntual + extracción + anclas (hecho; pendiente de CI verde).
- **Hecho:** M0 completo (CI verde con `docker compose up` + `/api/health`). M1: 5 PDFs reales en `backend/tests/fixtures/` (3 BOE, 2 BOJA); `agent/fetch.py` (robots.txt, rate limit, reintentos, ETag, límite de tamaño), `extract.py` (PyMuPDF, cabeceras/pies por repetición + fórmulas fijas, tablas con filetes como párrafo, OCR opcional con ocrmypdf), `segment.py` (párrafos por sangría/línea corta/salto/patrones jurídicos, anclas `{doc}#p{pág}-{orden}`, `heading_path`, `boxes`), `storage.py` (almacén local provisional) y `boeclaro ingest --url/--file/--source`. 49 tests, Ruff y mypy en verde. Web exportada en estático y `publish.ps1` para publicar (como webAmparo).
- **Decisiones:** la persistencia en Postgres + Alembic se aplaza a M4; en M1 se guarda en `storage.path` (JSON + PDF por SHA-256). Fuentes comprobadas: API de sumario del BOE OK; BOJA en `/boja/AAAA/NNN/` (no `/eboja/`).
- **Siguiente paso:** M2 — capa `llm/` (Anthropic y OpenAI-compatible), prompt §4.4 versionado, `verify.py` con rapidfuzz.
- **Bloqueos / pendiente del usuario:** conectar el repo en Cloudflare Pages (root `web`, build `npm run build`, salida `out`, `NODE_VERSION=22`). Decidir dónde se aloja la API (Cloudflare solo sirve la web estática).
- **Última actualización:** 2026-12-12.
