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

- **Hito actual:** M3 — Modo root (rastreo): hecho. M2 sigue a falta del test real con LLM.
- **Hecho:** M0 y M1 completos (CI verde). M2: `llm/` (Anthropic con salida estructurada + `fallbacks="default"`, y OpenAI-compatible), `agent/summarize.py` (prompt §4.4 `resumen-v1`, reintento con el error de validación, map-reduce por secciones), `agent/verify.py` (rapidfuzz ≥ 85), resúmenes en `summaries/<id>.json`, `boeclaro summarize --doc/--all/--force`. 64 tests + Ruff + mypy en verde. Scripts: `commit.ps1` (commit + push) y `publish.ps1` (checks + `commit.ps1`).
- **M3 y web:** `agent/discover/` (`boe_api.py` sumario JSON, `boja.py` día → boletín → secciones, `root_crawler.py` BFS con frontera reanudable en `storage.path/crawl/`, `url_list.py`) y `boeclaro crawl --source/--date/--since/--limit/--dry-run/--fresh`; probado en real (BOE 210 PDF, BOJA 110). Vista previa web (portada + ficha con resaltado por párrafo, `boeclaro export-web`). Web publicada en Cloudflare Pages (https://boje-agent.pages.dev/, conectada al repo: cada push a `main` despliega) con botón de donar destacado en la cabecera fija (icono de corazón) y botón alojado de PayPal (`NEXT_PUBLIC_PAYPAL_HOSTED_BUTTON_ID`, configurado) y buscador en la portada (cliente, sin tildes, filtro por boletín). 85 tests en verde.
- **Resúmenes sin coste (decisión del usuario, 2026-12-12):** de momento no se usa la API de Anthropic. Los resúmenes se redactan en local desde Claude Code siguiendo el prompt `resumen-v1`, se guardan en `data/resumenes/<id>.json` (versionados) y se cargan con `boeclaro import-summary`, que verifica cada cita (rapidfuzz ≥ 85) y no guarda si ninguna vale. Flujo: `import-summary` → `export-web` → commit y push (Cloudflare despliega). Primer resumen publicado: BOJA26-238-00005 (13/13 verificados).
- **Gemini gratis (2026-12-12):** `config.yaml` local con `gemini-3.5-flash` (la 2.5 ya no se da a cuentas nuevas) y `GEMINI_API_KEY` en `.env`. 8 documentos resumidos: 46/47 puntos verificados; el no verificado queda oculto. Todos los documentos de la web tienen resumen.
- **Málaga en el BOJA (2026-12-13):** 5 documentos del BOJA 238 resumidos con Gemini (37/38); 15 en la web. Corregido el id del BOJA: ahora `BOJAaa-nnn-ppppp-rrrrr` (antes se pisaban disposiciones con igual nº de páginas); las anclas de los resúmenes llevan el id, y las URL antiguas redirigen (`web/public/_redirects`). Las órdenes de `boeclaro` se ejecutan desde la raíz (`storage.path` es relativo).
- **Ficha extractiva sin IA (2026-12-13):** `agent/ficha.py` (plazos, importes, vigor, fechas, recursos; reglas con ancla de párrafo), exportada en `docs/<id>.json` como `ficha` y mostrada en la ficha web.
- **Botón de donar y R2 (2026-12-13):** el botón de la cabecera usa la página de pago del botón alojado (`https://www.paypal.com/ncp/payment/<NEXT_PUBLIC_PAYPAL_HOSTED_BUTTON_ID>`) y se ve arriba a la derecha en todas las páginas. `boeclaro/r2.py` + `boeclaro upload-pages [--dry-run]` (boto3, API S3 de R2; claves `R2_*` en `.env`); la web toma las imágenes de `NEXT_PUBLIC_PAGES_BASE_URL` (por defecto `/data/pages`). 114 tests en verde.
- **Tarea mensual de ayudas:** tarea en la nube `trig_01H2zg4dfpScsCuSunJCBBu7` (día 1 a las 9:00 Madrid): actualiza la sección de subvenciones de `NEXTACTION.md` y avisa por Gmail si hay novedades. Borrado: `BORRAR_TAREA_CLAUDE_CHECK_SUBVENCIONES.cmd`.
- **Decisiones:** Postgres + Alembic en M4; hasta entonces, almacén local en `storage.path`. En Windows usar `backend/.venv` (el Python de la Store falla con rutas largas al instalar `anthropic`). Con Claude no se envía `temperature`.
- **Siguiente paso:** ver `NEXTACTION.md` (tarea diaria con Gemini en GitHub Actions; antes, el usuario crea los secretos `GEMINI_API_KEY` y `R2_*` en GitHub).
- **Imágenes en R2 (2026-12-13):** bucket `boje-agent-pages` con las 106 imágenes; URL pública en `web/.env.production` (`NEXT_PUBLIC_PAGES_BASE_URL`); `web/public/data/pages/` en `.gitignore`. Flujo: `export-web` → `upload-pages` → push.
- **Tres documentos nuevos (2026-12-23):** BOE-A-2026-26785 (RDL 47/2026, medidas económicas), BOE-A-2026-26919 (RD 1111/2026, seguridad de los productos) y BOJA26-246-00004-16971 (mascarillas en centros sanitarios), resumidos con Gemini (30/30 verificados). 18 documentos en la web.
- **Visitas:** el usuario activó Cloudflare Web Analytics el 2026-12-23 (panel de Cloudflare → Web Analytics); no hay datos anteriores.
- **Oposiciones (2026-12-25):** fases 1 y 2 publicadas en `/oposiciones/<id>/`. Código: `agent/temario.py` (detección y temario), `calendario.py`, `oposicion.py` (datos con LLM verificados), `normas.py` (API de legislación consolidada), `material.py` (esquema y test) y `cli_oposiciones.py` (`boeclaro oposicion`, `normas`, `material`). Datos versionados: `data/festivos.yaml` (añadir cada año), `normas.yaml`, `normas_boe.json` y `material/`. Proceso para cada convocatoria: `data/plantillas/oposicion.md`; Claude solo revisa los «descartado». Gemini gratis: 20 peticiones al día por modelo en `gemini-3.5-flash`; cuando se agota o da 503, funciona `gemini-3.5-flash-lite`. Material de los temas comunes: 16 de 17 (el 2, Unión Europea, solo lleva enlaces). Revisados a mano a fondo: 1, 6, 7 y 8; en los demás se han leído las preguntas con su respuesta y su cita, pero no las explicaciones. La revisión encontró fallos que las comprobaciones automáticas no ven (ley mal atribuida, pregunta sin su condición): conviene leer las preguntas nuevas antes de publicar.
- **Bloqueos / pendiente del usuario:** ninguno.
- **Última actualización:** 2026-12-25.
