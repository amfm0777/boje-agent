# Próximas acciones — BOE·BOJA Claro

Última actualización: 2026-12-13. Web: https://boje-agent.pages.dev/

## Para ti (usuario)

1. Revisar las subvenciones propuestas (ver más abajo) y decidir a cuáles presentarse.
2. **Para la tarea diaria** (cuando quieras montarla): en GitHub → repo `boje-agent` → Settings →
   Secrets and variables → Actions → *New repository secret*, crear con los mismos valores que en
   `.env`: `GEMINI_API_KEY`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` y
   `R2_BUCKET`. Claude no puede verlos ni copiarlos por ti.
3. Ya hecho: clave de Gemini y claves de R2 en `.env`; bucket `boje-agent-pages` con acceso público;
   botón de donar arriba a la derecha en todas las páginas.
4. **Bases de Cortes de la Frontera y Mijas:** descargar los PDF de https://www.bopmalaga.es/ y
   dejarlos en `backend/tests/fixtures/`: BOP n.º 225 (23-11-2026, Cortes), n.º 135 (15-7-2026,
   Mijas) y n.º 144 (28-7-2026, rectificación de Mijas). La web prohíbe el acceso automático.

## Para la próxima sesión (Claude)

0. **Oposiciones:** fases 1 y 2 en marcha (diseño en `docs/superpowers/specs/`, proceso en
   `data/plantillas/oposicion.md`). Pendiente:
   - Material de los temas específicos de Marina Civil (43 por hacer de 50): lo genera la tarea diaria
     `.github/workflows/material.yml` en la rama `material-pendiente`, cuando exista el secreto
     `GEMINI_API_KEY`. Leer preguntas y explicaciones, corregir o borrar en esa rama y fusionar.
     Si se edita algo, `boeclaro actualizar-material` antes del commit.
   - Tema 2-23: acotar sus artículos en `data/normas.yaml` (pide una disposición adicional).
   - Fase 3 (bases de Cortes de la Frontera y Mijas): el BOP de Málaga prohíbe el acceso automático,
     así que depende de los PDF que descargue el usuario (punto 4 de arriba).
1. **Tarea diaria** (GitHub Actions, gratis): `crawl --match` de lo prioritario (p. ej. «malaga»)
   → `summarize` con Gemini → `export-web` → `upload-pages` → commit y push (Cloudflare despliega).
   - Necesita los secretos del punto 2 de arriba. El almacén (`data/store`) no está en el repo:
     decidir si se guarda como caché de Actions o se reconstruye desde las URL del índice.
   - Respetar el rastreo responsable (1 petición por segundo) y el límite gratuito de Gemini.
2. **Mejorar la ficha extractiva:** requisitos («estar en posesión de…»), número de plazas y órgano
   convocante.
3. **Dominio propio para R2** si crecen las visitas (la URL `r2.dev` tiene límite de peticiones):
   conectar el dominio al bucket y cambiar `web/.env.production`.
4. **M4** (búsqueda en el texto completo) cuando el proyecto madure. Servidor gratis posible:
   Oracle Cloud Always Free + Ollama.

### Cómo se trabaja ahora (referencia)

- Ejecutar las órdenes desde la raíz del repo (`storage.path` es relativo a la carpeta actual).
- Buscar e ingerir: `boeclaro crawl --source boja --since 2026-12-01 --match malaga --config config.yaml`
  (unas 140 peticiones por boletín, a 1 por segundo; `--dry-run` para solo listar).
- Resumir: `boeclaro summarize --all --config config.yaml` (Gemini gratis; solo los que faltan).
- Publicar: `boeclaro export-web --config config.yaml` → `boeclaro upload-pages` → commit y push.
- Imágenes de página en R2: https://pub-1457338205ea4a92b732ab738241dddb.r2.dev/pages
  (`web/.env.production`); `web/public/data/pages/` no se versiona.

## Hecho el 2026-12-13

- **Málaga en el BOJA:** 5 documentos del BOJA 238 (11-12-2026) resumidos con Gemini (37/38 citas
  verificadas). 15 documentos en la web, todos con resumen.
- **Fallo corregido:** el id del BOJA usaba el nº de páginas y dos disposiciones del mismo boletín
  se pisaban. Ahora es `BOJAaa-nnn-ppppp-rrrrr`; resúmenes migrados y URL antiguas redirigidas
  (`web/public/_redirects`). También se arregló el fallo de la consola de Windows con `←`.
- **Ficha extractiva sin IA** (`agent/ficha.py`): plazos, importes, entrada en vigor, fechas y
  plazos de recurso, cada dato con el ancla de su párrafo; en la web como «Datos clave».
- **Botón de donar** visible arriba a la derecha en todas las páginas (antes no aparecía).
- **Imágenes en Cloudflare R2:** `boeclaro upload-pages` (solo sube lo nuevo); 106 imágenes
  subidas y comprobadas; el repo deja de crecer con ellas.
- 114 tests, Ruff y mypy en verde; CI de GitHub en verde.

## Hecho el 2026-12-12

- M3: descubrimiento por sumario del BOE, boletín diario del BOJA y rastreo BFS reanudable
  (`boeclaro crawl`, con `--match` para filtrar por tema).
- Web publicada en Cloudflare Pages, con buscador en la portada y botón de donación de PayPal.
- Resúmenes sin coste: `boeclaro import-summary` (redactados en local) y Gemini gratis; 10 documentos.
- Soporte de modelos gratuitos (Gemini/Groq): carga de `.env`, reintentos ante 429.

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
