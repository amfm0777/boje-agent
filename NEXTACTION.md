# Próximas acciones — BOE·BOJA Claro

Última actualización: 2026-12-12. Web: https://boje-agent.pages.dev/

## Para ti (usuario)

1. **Clave gratuita de Google AI Studio (Gemini)**
   - Créala en https://aistudio.google.com/apikey (gratis, sin tarjeta).
   - Añade una línea en el archivo `.env` de la raíz del repo: `GEMINI_API_KEY=tu_clave`.
     `.env` está en `.gitignore`: nunca se sube. No la pegues en el chat.
   - Alternativa: Groq (https://console.groq.com/keys) → `GROQ_API_KEY=…` y cambiar el bloque
     `llm` de `config.yaml` por el de Groq que está comentado en `config.example.yaml`.
2. Nada más bloqueante. La web, Cloudflare Pages y el botón de PayPal ya funcionan.

## Para la próxima sesión (Claude)

1. **Probar Gemini gratis** (cuando exista `GEMINI_API_KEY` en `.env`; `config.yaml` local ya
   apunta a `gemini-2.5-flash`):
   - `cd backend && .venv/Scripts/python -m boeclaro.cli summarize --doc BOE-A-2026-25329 --config ../config.yaml`
   - Si el modelo no existe, consultar la lista de modelos de AI Studio y cambiar `llm.model`.
   - Comparar calidad con el resumen hecho a mano de `BOJA26-238-00005` (13/13 citas verificadas).
2. **Resumir los 9 documentos pendientes** (5 de Málaga añadidos hoy + 4 de la vista previa):
   - Málaga: BOE-A-2026-25329 (Mijas, plaza), BOE-A-2026-26063 (Cortes de la Frontera, plazas),
     BOE-A-2026-25666 (Ronda, concurso), BOE-A-2026-25931 (UMA, Máster en Biotecnología),
     BOE-A-2026-25273 (Autoridad Portuaria de Málaga).
   - Luego `export-web`, commit y push (Cloudflare despliega solo).
3. **Málaga en el BOJA:** la búsqueda se paró a medias.
   - Comando: `boeclaro crawl --source boja --date 2026-12-11 --match malaga --dry-run --config config.yaml`
   - Unas 140 peticiones por día de boletín, a 1 por segundo.
4. **Ficha extractiva sin IA** (opción 5): plazos, importes y fechas sacados con reglas, para
   documentos sin resumen.
5. **Tarea diaria** (GitHub Actions, gratis): `crawl --match` de lo prioritario → `summarize` con
   Gemini → `export-web` → push. Antes: mover las imágenes de página a Cloudflare R2 para que el
   repo no crezca.
6. **M4** (búsqueda en el texto completo) cuando el proyecto madure. Servidor gratis posible:
   Oracle Cloud Always Free + Ollama.

## Hecho hoy

- M3: descubrimiento por sumario del BOE, boletín diario del BOJA y rastreo BFS reanudable
  (`boeclaro crawl`, con `--match` para filtrar por tema, p. ej. «malaga»).
- Web publicada en Cloudflare Pages, con buscador en la portada y botón de donación de PayPal.
- Resúmenes sin coste: `boeclaro import-summary` (redactados en local, citas verificadas) y
  `boeclaro reprocess`.
- Soporte de modelos gratuitos (Gemini/Groq): carga de `.env`, reintentos ante 429, esquema JSON
  compatible y modo `json_object`.
- 5 documentos de Málaga añadidos (10 en total en la web).
