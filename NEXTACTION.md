# Próximas acciones — BOE·BOJA Claro

Última actualización: 2026-12-13. Web: https://boje-agent.pages.dev/

## Para ti (usuario)

1. ✅ Clave de Gemini puesta en `.env` (modelo `gemini-3.5-flash`, gratis).
2. Revisar las subvenciones propuestas (ver más abajo) y decidir a cuáles presentarse.
3. **Crear el bucket de Cloudflare R2** para las imágenes de página (necesario para la tarea
   diaria; el código ya está listo: `boeclaro upload-pages`). Gratis hasta 10 GB, sin coste de
   salida; Cloudflare pide una tarjeta o PayPal para activar R2 aunque no se cobre nada.
   1. https://dash.cloudflare.com → **R2 Object Storage** → activar R2 (si lo pide) →
      **Create bucket** → nombre `boje-agent-pages`, ubicación automática.
   2. En el bucket → **Settings** → **Public access** → **R2.dev subdomain** → *Allow*. Copia la
      URL pública (`https://pub-….r2.dev`).
   3. **R2** → **Manage API tokens** → **Create API token** → permiso *Object Read & Write*,
      solo para `boje-agent-pages`. Copia *Access Key ID* y *Secret Access Key* (el secreto solo
      se muestra una vez). El *Account ID* aparece en la página principal de R2.
   4. Añade a `.env` (nunca al repo): `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`
      y `R2_BUCKET=boje-agent-pages`. Pásame la URL pública del paso 2 (no es secreta).
4. El botón de donar ya está arriba a la derecha en todas las páginas.

## Para la próxima sesión (Claude)

1. ~~Probar Gemini gratis~~ hecho: los 10 documentos tienen resumen (46/47 puntos verificados con Gemini).
   Detalle anterior: **Probar Gemini gratis** (cuando exista `GEMINI_API_KEY` en `.env`; `config.yaml` local ya
   apunta a `gemini-2.5-flash`):
   - `cd backend && .venv/Scripts/python -m boeclaro.cli summarize --doc BOE-A-2026-25329 --config ../config.yaml`
   - Si el modelo no existe, consultar la lista de modelos de AI Studio y cambiar `llm.model`.
   - Comparar calidad con el resumen hecho a mano de `BOJA26-238-00005` (13/13 citas verificadas).
2. ~~Resumir los 9 documentos pendientes~~ hecho. (5 de Málaga añadidos hoy + 4 de la vista previa):
   - Málaga: BOE-A-2026-25329 (Mijas, plaza), BOE-A-2026-26063 (Cortes de la Frontera, plazas),
     BOE-A-2026-25666 (Ronda, concurso), BOE-A-2026-25931 (UMA, Máster en Biotecnología),
     BOE-A-2026-25273 (Autoridad Portuaria de Málaga).
   - Luego `export-web`, commit y push (Cloudflare despliega solo).
3. ~~Málaga en el BOJA~~ hecho (2026-12-13): 5 documentos del BOJA 238 (11-12-2026) resumidos con
   Gemini (37/38 citas verificadas). 15 documentos en la web.
   - Se corrigió un fallo: el id del BOJA (`BOJAaa-nnn-ppppp`) usaba el nº de páginas y dos
     disposiciones del mismo boletín se pisaban. Ahora es `BOJAaa-nnn-ppppp-rrrrr` (nº de
     disposición). Las URL antiguas de la web redirigen con `web/public/_redirects`.
   - Ejecutar las órdenes desde la raíz del repo: `storage.path` es relativo a la carpeta actual.
   - Otros días: `boeclaro crawl --source boja --since 2026-12-01 --match malaga --config config.yaml`
     (unas 140 peticiones por boletín, a 1 por segundo).
4. ~~Ficha extractiva sin IA~~ hecho (2026-12-13): `agent/ficha.py` saca con reglas plazos,
   importes, entrada en vigor, fechas y plazos de recurso, cada uno con el ancla de su párrafo.
   `export-web` la añade a cada documento (`ficha`); la web la muestra abierta («Datos clave») si no
   hay resumen y plegada («Datos detectados en el texto») si lo hay.
   - Mejoras posibles: requisitos («estar en posesión de…»), número de plazas, órgano convocante.
5. **Pasar las imágenes a R2** (cuando estén las claves en `.env`):
   - `boeclaro upload-pages --dry-run` y luego `boeclaro upload-pages` (desde la raíz; solo sube
     lo nuevo o cambiado).
   - En Cloudflare Pages → Settings → Variables: `NEXT_PUBLIC_PAGES_BASE_URL=https://pub-….r2.dev/pages`
     y redesplegar. Comprobar que las páginas del original se ven.
   - Solo entonces: añadir `web/public/data/pages/` a `.gitignore` y
     `git rm -r --cached web/public/data/pages`.
6. **Tarea diaria** (GitHub Actions, gratis): `crawl --match` de lo prioritario → `summarize` con
   Gemini → `export-web` → `upload-pages` → push. Secretos en GitHub: `GEMINI_API_KEY` y `R2_*`.
7. **M4** (búsqueda en el texto completo) cuando el proyecto madure. Servidor gratis posible:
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

## Subvenciones y premios posibles (búsqueda del 2026-12-12)

Ninguna encaja perfecta: casi todas piden ser autónomo o empresa. Verificar plazos en la fuente oficial.

| Opción | Importe | Plazo | Encaje |
|---|---|---|---|
| NLnet Restack (fondos UE, código abierto) | 5.000–50.000 € | 3 ene 2027, 12:00 CET (el portal UE dice 3 feb) | Admite particulares y exige licencia libre. Pega: excluye proyectos de IA generativa; habría que presentar la parte de datos abiertos, anclas y verificación de citas. https://nlnet.nl/restack/ |
| Junta de Andalucía: empresas tecnológicas innovadoras (FEDER 2021-2027) | Según convocatoria | Bases: Orden de 11-3-2026; falta la convocatoria | Requiere crear empresa/startup; incubación y aceleración. https://www.juntadeandalucia.es/boja/2026/52/9 |
| Innovactiva (Instituto Andaluz de la Juventud) | Según convocatoria | La de 2026 salió en febrero; vigilar la de 2027 | Solo jóvenes; valora proyectos tecnológicos. https://www.juntadeandalucia.es/boja/2026/44/2.html |
| Premios de reutilización de datos abiertos (Madrid 2026: 15.000 €; Aporta de datos.gob.es) | Premios | Madrid 2026 cerrado (mayo); vigilar 2027 | Muy buen encaje temático (reutiliza datos públicos). https://datos.madrid.es/pages/premios-de-reutilizacion-2026 |

Idea: usar el propio proyecto para vigilar convocatorias:
`boeclaro crawl --source boe --since 2026-12-01 --match subvencion --match tecnolog --dry-run --config config.yaml`

## Tarea mensual de ayudas (Claude, en la nube)

- **Qué hace:** el día 1 de cada mes a las 9:00 (hora de Madrid) un agente de Claude busca ayudas, verifica los
  plazos en fuentes oficiales, actualiza la tabla de arriba y hace commit y push. Si encuentra una convocatoria
  nueva o con plazo en los próximos 45 días, envía un correo a tu Gmail (solo envía; no lee otros correos).
- **Ver o editar:** https://claude.ai/code/routines/trig_01H2zg4dfpScsCuSunJCBBu7
- **Primera ejecución:** 1 de enero de 2027.

### Cómo borrar la tarea

Claude no tiene ninguna API para borrar tareas: solo se borran desde la web con tu sesión iniciada.

1. Haz doble clic en `BORRAR_TAREA_CLAUDE_CHECK_SUBVENCIONES.cmd` (raíz del repo): abre la página de la tarea.
   - O entra a mano en https://claude.ai/code/routines y abre «Revisión mensual de ayudas — BOE·BOJA Claro».
2. Abre el menú (⋯) o «Settings» de la tarea.
3. Pulsa **Delete** (Eliminar) y confirma.
4. Para solo pausarla, desactiva el interruptor **Enabled**. También puedes pedírselo a Claude Code
   («desactiva la tarea de ayudas»): desactivarla sí se puede hacer desde aquí.
