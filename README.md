# BOE·BOJA Claro — Indexador de boletines oficiales en lenguaje de calle

> Web que indexa el **BOE** (Boletín Oficial del Estado) y el **BOJA** (Boletín Oficial de la Junta de Andalucía), resume cada disposición en **lenguaje llano** y enlaza **cada frase del resumen con el párrafo exacto del PDF** que la respalda. Incluye un buscador híbrido (texto + semántico).

Este README es a la vez **documentación** y **especificación de implementación para Claude Code**. Ver la sección [Instrucciones para Claude Code](#instrucciones-para-claude-code).

---

## 1. Qué hace

1. **Agente de indexación** que obtiene PDFs de dos formas:
   - **Modo root (rastreo):** parte de una URL raíz y descubre los PDF que cuelgan de ella.
   - **Modo puntual:** procesa una lista de URLs concretas de PDF.
2. **Extrae el texto** de cada PDF conservando la posición de cada párrafo (página, orden y coordenadas).
3. **Resume** cada documento en lenguaje de calle con un LLM.
4. **Trazabilidad (tracking):** cada punto del resumen apunta a uno o más párrafos del original. En la web, al pulsar un punto se abre el PDF en la página correcta con el párrafo resaltado.
5. **Buscador**, con filtros por boletín, fecha, sección, órgano emisor y tipo de disposición.

---

## 2. Arquitectura

```
                 ┌──────────────────────┐
 config.yaml ──▶ │  Agente (worker)     │
                 │  1. discover         │  modo root / modo urls
                 │  2. fetch + hash     │  dedupe por SHA-256
                 │  3. extract          │  PyMuPDF (+ OCR fallback)
                 │  4. segment          │  párrafos con ancla
                 │  5. summarize (LLM)  │  JSON con citas a párrafos
                 │  6. verify citations │  descarta citas inválidas
                 │  7. index            │  FTS + embeddings
                 └─────────┬────────────┘
                           ▼
                 ┌──────────────────────┐        ┌───────────────────┐
                 │ PostgreSQL + pgvector│◀──────▶│ API (FastAPI)     │
                 └──────────────────────┘        └─────────┬─────────┘
                                                           ▼
                                                 ┌───────────────────┐
                                                 │ Web (Next.js +    │
                                                 │ pdf.js visor)     │
                                                 └───────────────────┘
```

### Stack

| Capa | Elección | Motivo |
|---|---|---|
| Agente / API | Python 3.12, FastAPI, httpx, Typer (CLI) | Ecosistema PDF/NLP |
| Extracción PDF | PyMuPDF (`fitz`), OCR con `ocrmypdf`/Tesseract `spa` si no hay capa de texto | Devuelve bloques con bbox |
| BD | PostgreSQL 16 + `pgvector` + FTS `spanish` | Búsqueda híbrida en un solo motor |
| Cola | Tabla `jobs` en Postgres (`SELECT … FOR UPDATE SKIP LOCKED`) | Sin Redis en el MVP |
| LLM | Proveedor configurable: Anthropic (Claude) u OpenAI-compatible (Ollama, vLLM, LM Studio) | Permite usar modelo local en GPU |
| Embeddings | Configurable: local (`intfloat/multilingual-e5-base`) o API | Español de calidad |
| Frontend | Next.js (App Router) + Tailwind + `pdfjs-dist` | Visor con resaltado por bbox |
| Despliegue | `docker compose` (db, api, worker, web) | Un solo comando |

---

## 3. Configuración

Archivo `config.yaml` (lo **mínimo obligatorio es la web raíz** o una lista de URLs).

```yaml
# ---------- Fuentes ----------
sources:
  - id: boe
    name: "Boletín Oficial del Estado"
    root: "https://www.boe.es/"            # OBLIGATORIO en modo root
    mode: root                              # root | urls | api
    api:                                    # opcional: si existe API de datos abiertos, se prefiere a rastrear
      enabled: true
      sumario_url: "https://www.boe.es/datosabiertos/api/boe/sumario/{yyyymmdd}"   # verificado (Accept: application/json)
    crawl:
      max_depth: 3
      allow_patterns: ["^https://www\\.boe\\.es/boe/dias/.*\\.pdf$"]
      deny_patterns: ["/buscar/", "\\?.*print"]
      same_domain_only: true
    schedule: "0 9 * * 1-6"                 # cron: BOE se publica de lunes a sábado

  - id: boja
    name: "Boletín Oficial de la Junta de Andalucía"
    root: "https://www.juntadeandalucia.es/boja/"    # índices /boja/AAAA/NNN/ y /boja/AAAAMMDD.html
    mode: root
    crawl:
      max_depth: 4
      allow_patterns: ["\\.pdf$"]
      same_domain_only: true
    schedule: "0 10 * * 1-5"

  - id: puntuales
    name: "URLs concretas"
    mode: urls
    urls:
      - "https://www.boe.es/boe/dias/2026/12/11/pdfs/BOE-A-2026-XXXXX.pdf"
      - "https://www.juntadeandalucia.es/eboja/2026/XXX/BOJA26-XXX-XXXXX.pdf"

# ---------- Rastreo responsable ----------
crawler:
  user_agent: "BOEBOJAClaro/0.1 (+contacto@tudominio.es)"
  respect_robots_txt: true
  rate_limit_rps: 1                 # peticiones/segundo por dominio
  timeout_s: 30
  max_pdf_mb: 50
  retries: 3

# ---------- LLM ----------
llm:
  provider: anthropic               # anthropic | openai_compatible
  model: "claude-sonnet-5-5"
  base_url: null                    # p. ej. http://localhost:11434/v1 para Ollama
  api_key_env: "ANTHROPIC_API_KEY"
  max_input_tokens: 150000          # documentos más largos → map-reduce por secciones
  temperature: 0.2

embeddings:
  provider: local                   # local | openai_compatible
  model: "intfloat/multilingual-e5-base"
  dim: 768

# ---------- Resumen ----------
summary:
  reading_level: "calle"            # calle | tecnico
  max_points: 8
  include_fields: [que_es, a_quien_afecta, que_cambia, plazos, cuantias, entrada_en_vigor]
```

Variables de entorno (`.env`): `DATABASE_URL`, `ANTHROPIC_API_KEY` u `OPENAI_API_KEY`, `CONFIG_PATH`.

---

## 4. El agente

### 4.1 Funciones a partir de un root o de URLs

```bash
# Modo root: rastrea a partir de la raíz configurada
boeclaro crawl --source boe                          # sumario de hoy
boeclaro crawl --source boe --date 2026-12-11 --dry-run   # solo listar
boeclaro crawl --source boja --since 2026-12-01 --limit 20

# Modo URLs puntuales (desde config o línea de comandos)
boeclaro ingest --source puntuales
boeclaro ingest --url https://www.boe.es/boe/dias/2026/12/11/pdfs/BOE-A-2026-XXXXX.pdf
boeclaro ingest --file ./descargas/BOJA26-238-00014.pdf   # PDF local

# Reprocesar un documento (p. ej. tras cambiar el prompt)
# Resumir con el LLM y verificar las citas (--force rehace; --all, todos)
boeclaro summarize --doc BOE-A-2026-XXXXX
boeclaro summarize --all

# Volver a extraer y segmentar desde el PDF guardado (reverifica el resumen si lo hay)
boeclaro reprocess --doc BOE-A-2026-XXXXX
boeclaro reprocess --all

# Resumen redactado fuera del LLM (p. ej. en local, sin coste de API):
# mismo formato JSON del §4.4; las citas se verifican igual y si ninguna vale no se guarda
boeclaro import-summary --doc BOJA26-238-00005 --file data/resumenes/BOJA26-238-00005.json

# Worker continuo + planificador cron
boeclaro worker
boeclaro scheduler
```

En ambos modos se aplica la misma tubería; solo cambia el paso `discover`.

**Fuentes comprobadas (2026-12-12):**
- BOE: la API de sumario diario devuelve JSON con `identificador`, `titulo` y `url_pdf` de cada disposición. Los PDF están en `/boe/dias/AAAA/MM/DD/pdfs/`, que `robots.txt` permite.
- BOJA: `/boja/AAAA/` lista los días (`/boja/AAAAMMDD.html`), cada día enlaza al boletín `/boja/AAAA/NNN/` y este a los PDF (`BOJAAA-NNN-NNNNN-…pdf`). También hay feeds por sección en `/boja/distribucion/s*.xml`.

**Estado de M3:** `boeclaro crawl` elige la estrategia con `discovery` (o la deduce): `boe_api` lee el sumario JSON del día (210 PDF el 11-12-2026); `boja` va de la página del día al índice del boletín y sus secciones, y se queda con las disposiciones (descarta el PDF del sumario; 110 PDF el 10-12-2026 con 139 peticiones); `crawl` es el BFS genérico. Los PDF cuya URL ya está en el almacén no se vuelven a pedir. La frontera se guarda en `storage.path/crawl/` tras cada página: si el proceso se corta (o se alcanza `--limit` / `--max-pages`), la siguiente ejecución continúa; `--fresh` la descarta.

**Estado de M1:** hasta M4 la ingesta guarda en un almacén local (`storage.path`): el PDF original por SHA-256, `documents/<id>.json` con los párrafos y sus anclas, e `index.json` para deduplicar por hash y reutilizar `ETag`/`Last-Modified`.

### 4.2 Tubería por documento

| Paso | Detalle |
|---|---|
| `discover` | **root:** BFS limitado por `max_depth`, `allow/deny_patterns`, `robots.txt`. Si `api.enabled`, se lee el sumario del día y se toman los enlaces PDF de ahí (más fiable que rastrear HTML). **urls:** lista directa. |
| `fetch` | Descarga con `If-Modified-Since`/ETag. SHA-256 del binario → si ya existe, se omite. Se guarda el PDF original (almacenamiento local o S3). |
| `extract` | PyMuPDF `page.get_text("dict")` → bloques con `bbox`. Si una página no tiene texto → OCR. Se eliminan cabeceras/pies repetidos (detectados por frecuencia y posición). |
| `segment` | Se unen bloques en **párrafos lógicos** (por sangría, espaciado y patrones jurídicos: `Artículo N.`, `Disposición adicional`, `1.`, `a)`). Cada párrafo recibe un **ancla estable**. |
| `metadata` | Del sumario o del propio texto: identificador (`BOE-A-AAAA-NNNNN`), fecha, sección, órgano emisor, rango (Ley, Real Decreto, Orden, Resolución, Anuncio…), título. |
| `summarize` | LLM con texto **numerado por ancla** (ver 4.4). Salida JSON estricta. |
| `verify` | Cada cita debe apuntar a un ancla existente; la `quote` de apoyo debe aparecer (coincidencia aproximada ≥ 0.85) en ese párrafo. Los puntos sin cita válida se marcan como `unverified` y no se muestran por defecto. |
| `index` | FTS (`to_tsvector('spanish', …)`) de párrafos, título y resumen; embeddings por párrafo y por punto de resumen. |

### 4.3 Ancla de párrafo (base del tracking)

```
{doc_id}#p{página}-{orden}        ej.  BOE-A-2026-21345#p3-12
```

Se guarda además: `char_start`, `char_end` (en el texto completo), `bbox` `[x0,y0,x1,y1]` por cada línea del párrafo (un párrafo puede cruzar columnas o páginas → lista de `{page, bbox}`), `text`, `heading_path` (p. ej. `["Capítulo II", "Artículo 7"]`).

### 4.4 Prompt de resumen (contrato)

Entrada al modelo: metadatos + párrafos con formato `[BOE-A-2026-21345#p3-12] texto…`.

Instrucciones clave:
- Escribe para una persona sin formación jurídica. Frases cortas, sin latinajos ni jerga; si un término técnico es inevitable, explícalo entre paréntesis.
- **No inventes nada.** Cada punto debe citar al menos un ancla y una cita literal breve (≤ 25 palabras) del párrafo citado.
- Si el documento no afecta a ciudadanos de a pie (p. ej. un nombramiento), dilo en una línea.
- No es asesoramiento legal.

Salida JSON (validada con Pydantic; si falla, se reintenta con el error):

```json
{
  "titulo_llano": "Suben las ayudas al alquiler para menores de 35 en Andalucía",
  "en_una_frase": "…",
  "tipo": "ayuda | obligacion | prohibicion | nombramiento | convocatoria | otro",
  "a_quien_afecta": ["jóvenes de 18 a 35 años con contrato de alquiler en Andalucía"],
  "puntos": [
    {
      "texto": "Puedes recibir hasta 250 € al mes durante 2 años.",
      "citas": [{"ancla": "BOJA26-240-00012#p2-4", "quote": "una cuantía máxima de 250 euros mensuales"}]
    }
  ],
  "plazos": [{"que": "Solicitud", "desde": "2026-12-12", "hasta": "2027-01-31", "citas": [...]}],
  "cuantias": [{"importe": 250, "moneda": "EUR", "periodicidad": "mensual", "citas": [...]}],
  "entrada_en_vigor": {"fecha": "2026-12-12", "citas": [...]}
}
```

Documentos largos (> `max_input_tokens`): **map-reduce** por secciones (`heading_path`), conservando anclas en el resumen parcial y fusionando al final.

**Implementación (M2):**
- `llm/anthropic.py` usa salida estructurada (`messages.parse` con el modelo Pydantic `Resumen`) y activa el respaldo del servidor (`fallbacks="default"`): si el modelo declina, la API reintenta en su modelo de respaldo. No envía `temperature`, que los modelos actuales de Claude rechazan; la profundidad se ajusta con `llm.effort`. Credenciales: `ant auth login` o la variable `ANTHROPIC_API_KEY`.
- `llm/openai_compat.py` llama a `/chat/completions` con `response_format: json_schema`.
- El prompt está versionado (`PROMPT_VERSION = "resumen-v1"`). Si cambia, `boeclaro summarize --all` rehace los resúmenes antiguos.
- `verify.py` marca una cita como válida si el ancla existe y la cita aparece en su párrafo con `rapidfuzz.partial_ratio ≥ 85` (tras normalizar comillas y espacios). Un punto se verifica con una cita válida.
- El resumen se guarda en `summaries/<id>.json` con modelo, versión del prompt, tokens y la verificación de cada punto.

---

## 5. Modelo de datos (PostgreSQL)

```sql
sources(id text pk, name, config jsonb)
documents(id text pk,             -- BOE-A-2026-21345 / id BOJA
          source_id fk, url, sha256 unique, pub_date date,
          section, issuer, rank, title, pages int,
          status text,            -- discovered|fetched|extracted|summarized|indexed|error
          error text, created_at, updated_at)
paragraphs(anchor text pk, doc_id fk, page int, ord int,
           heading_path text[], text, char_start int, char_end int,
           boxes jsonb,           -- [{page, bbox:[x0,y0,x1,y1]}]
           tsv tsvector, embedding vector(768))
summaries(doc_id pk fk, model, prompt_version, json jsonb, created_at)
summary_points(id pk, doc_id fk, ord int, kind text,   -- punto|plazo|cuantia|vigor
               text, verified bool, embedding vector(768), tsv tsvector)
point_citations(point_id fk, anchor fk, quote text, score real)
jobs(id pk, doc_id, step, status, attempts, run_after, last_error)
crawl_frontier(url pk, source_id, depth, status, last_seen)
```

Índices: GIN en `tsv`, HNSW en `embedding`, B-tree en `(source_id, pub_date)`.

---

## 6. API

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/api/search?q=&source=&from=&to=&rank=&issuer=&page=` | Búsqueda híbrida. Devuelve documentos con los puntos de resumen y párrafos que encajan, más sus anclas. |
| GET | `/api/documents/{id}` | Metadatos + resumen con citas. |
| GET | `/api/documents/{id}/paragraphs` | Párrafos con `boxes` (para el resaltado). |
| GET | `/api/documents/{id}/pdf` | PDF original (proxy/caché). |
| GET | `/api/anchor/{anchor}` | Resuelve un ancla → doc, página, boxes, texto. |
| GET | `/api/today?source=boe` | Lo publicado hoy, resumido. |
| POST | `/api/ingest` | `{url}` o `{source_id}` → encola (protegido con token admin). |
| GET | `/api/jobs` | Estado de la cola (admin). |

**Ranking híbrido:** `score = 0.5·rank_fts_norm + 0.5·cosine` (Reciprocal Rank Fusion como alternativa). La consulta se expande con un pequeño diccionario coloquial → jurídico (`paro` → `prestación por desempleo`, `alquiler` → `arrendamiento`…), en `data/sinonimos.yaml`.

---

## 7. Web

- **Portada:** buscador + “Hoy en el BOE / BOJA” (tarjetas con `titulo_llano`, `en_una_frase`, etiquetas de tipo y a quién afecta).
- **Ficha de documento:** dos columnas.
  - Izquierda: resumen en lenguaje de calle. Cada punto lleva un chip `¶` con el ancla.
  - Derecha: visor pdf.js. **Al pulsar un punto**: salta a la página, dibuja un rectángulo semitransparente sobre los `boxes` del párrafo y hace scroll; la cita literal se subraya.
  - En sentido inverso: al pasar el ratón por un párrafo del PDF se iluminan los puntos del resumen que lo citan.
- **Enlaces profundos:** `/doc/BOE-A-2026-21345#p3-12` abre directamente el párrafo resaltado.
- Aviso fijo: *“Resumen automático orientativo. No es asesoramiento jurídico. El texto válido es el publicado en el boletín oficial.”* + enlace a la fuente original.
- Accesible (WCAG AA), móvil primero y modo lectura fácil.

---

## 8. Funciones adicionales (roadmap)

- [ ] **Alertas**: palabras clave, órgano o tipo → email/RSS/Telegram diario.
- [ ] **“¿Me afecta?”**: preguntas en lenguaje natural sobre un documento (RAG restringido a sus párrafos y con citas obligatorias).
- [ ] **Ficha práctica**: plazos en calendario (.ics), cuantías, requisitos y dónde presentarlo.
- [ ] **Referencias cruzadas**: detecta “se modifica el artículo X de la Ley Y” y enlaza con la norma afectada.
- [ ] **Glosario jurídico** emergente al pasar el ratón por términos técnicos.
- [ ] **Comparador** de versiones de una misma convocatoria o corrección de errores.
- [ ] **Exportar** resumen + citas a PDF o Markdown.

---

## 9. Estructura del repositorio

```
boe-boja-claro/
├── README.md
├── CLAUDE.md                  # reglas de trabajo para Claude Code (generar en M0)
├── docker-compose.yml
├── config.example.yaml
├── .env.example
├── data/sinonimos.yaml
├── backend/
│   ├── pyproject.toml
│   ├── boeclaro/
│   │   ├── cli.py             # Typer: crawl, ingest, reprocess, worker, scheduler
│   │   ├── config.py          # Pydantic settings + carga YAML
│   │   ├── db/ (models.py, migrations/ con Alembic)
│   │   ├── agent/
│   │   │   ├── discover/ (root_crawler.py, url_list.py, boe_api.py, boja.py)
│   │   │   ├── fetch.py
│   │   │   ├── extract.py     # PyMuPDF + OCR fallback
│   │   │   ├── segment.py     # párrafos + anclas
│   │   │   ├── summarize.py   # prompt, map-reduce, validación JSON
│   │   │   ├── verify.py      # comprobación de citas
│   │   │   └── index.py       # tsvector + embeddings
│   │   ├── llm/ (base.py, anthropic.py, openai_compat.py)
│   │   ├── search/hybrid.py
│   │   └── api/ (main.py, routes/)
│   └── tests/
│       ├── fixtures/          # 3-5 PDFs reales de BOE y BOJA
│       └── test_*.py
└── web/
    ├── package.json
    └── src/app/ (page.tsx, doc/[id]/page.tsx, components/PdfViewer.tsx, SummaryPanel.tsx)
```

---

## 10. Puesta en marcha

```bash
cp .env.example .env
docker compose up --build
# Web: http://localhost:3000   API: http://localhost:8000/docs
# Health: http://localhost:8000/api/health
```

En este primer hito, `docker compose up --build` arranca la base de datos,
la API, un worker inactivo y la página inicial. La configuración predeterminada
es `config.example.yaml`; para usar una copia propia, crea `config.yaml` y cambia
`CONFIG_PATH=./config.yaml` en `.env`. La ingesta y las migraciones todavía no
están implementadas.

Para ejecutar los tests del backend con Python 3.12 o posterior:

```bash
cd backend
python -m pip install -e ".[dev]"
python -m pytest
```

### Publicar

```powershell
.\publish.ps1 "Describe el cambio"   # checks + commit + push (despliega la web)
.\commit.ps1 "Describe el cambio"    # solo commit + push, sin checks
.\commit.ps1 "WIP" -NoPush           # solo commit local
```

Para desarrollo local en Windows conviene un entorno virtual con ruta corta (el Python de la Microsoft Store falla con rutas largas al instalar `anthropic`): `cd backend; python -m venv .venv; .venv\Scripts\python -m pip install -e ".[dev]"`. `publish.ps1` usa `backend\.venv` si existe.

El script trae los cambios remotos, pasa Ruff, mypy, los tests (sin `llm`) y el
build de la web, se niega a subir `.env` u otros secretos, hace commit y push a
`main`. Cloudflare Pages despliega la web estática al detectar el push:

- Root directory: `web`
- Build command: `npm run build`
- Build output directory: `out`
- Publicada en https://boje-agent.pages.dev/ (cada push a `main` despliega).
- Variable de entorno: `NODE_VERSION=22`. Si el asistente pide las variables de `.env.example` (p. ej. `ANTHROPIC_API_KEY`), basta un valor de relleno: la web no las usa y la clave real nunca debe ir a Cloudflare.
- Botón de donación: `NEXT_PUBLIC_PAYPAL_DONATE_URL` con el enlace de PayPal (`https://www.paypal.com/donate/?hosted_button_id=…` o `https://paypal.me/usuario`). Sin esa variable el botón no aparece.
- Botón alojado de PayPal en la portada ("Apoya el proyecto"): `NEXT_PUBLIC_PAYPAL_HOSTED_BUTTON_ID` con el `hostedButtonId` que da PayPal. El client-id ya está en `web/src/components/PayPalDonate.jsx` (es público; se puede cambiar con `NEXT_PUBLIC_PAYPAL_CLIENT_ID`).

La web es una exportación estática de Next.js; la API (FastAPI + Postgres +
worker) necesita un servidor propio y se configurará con `NEXT_PUBLIC_API_URL`.

---

## Instrucciones para Claude Code

Implementa el proyecto **por hitos** y no avances al siguiente sin que pasen los tests del actual. Haz un commit por hito.

**M0 — Esqueleto**
- Crea la estructura del §9, `docker-compose.yml` (postgres+pgvector, api, worker, web), carga de `config.yaml` con validación Pydantic y `CLAUDE.md` con las convenciones (ruff, mypy, pytest, tipado estricto).
- ✅ `docker compose up` arranca y `GET /api/health` responde 200.

**M1 — Ingesta puntual + extracción + anclas**
- `boeclaro ingest --url`: fetch, SHA-256, dedupe, extracción con PyMuPDF, segmentación en párrafos con anclas y `boxes`.
- Antes de codificar los parsers, **descarga 2 PDFs reales de BOE y 2 de BOJA** en `tests/fixtures/` e inspecciona su maquetación (columnas, cabeceras, pies).
- ✅ Tests: cada párrafo tiene ancla única y estable entre ejecuciones; cabeceras y pies eliminados; `Artículo N.` siempre inicia párrafo.

**M2 — Resumen con citas verificadas**
- Capa `llm/` con proveedor Anthropic y OpenAI-compatible. Prompt del §4.4 versionado (`prompt_version`). Validación JSON con reintento. `verify.py` con coincidencia aproximada (rapidfuzz).
- ✅ Test con LLM simulado: una cita a un ancla inexistente queda `verified=false`. Test real (marcado `@pytest.mark.llm`) sobre una fixture.

**M3 — Modo root (rastreo)**
- Crawler BFS con `robots.txt`, rate limit por dominio, patrones allow/deny, `crawl_frontier` persistente y reanudable.
- **Comprueba la API de datos abiertos del BOE** (sumario diario) y úsala si funciona; para BOJA, inspecciona la estructura real de `juntadeandalucia.es/eboja` y escribe `discover/boja.py` en consecuencia. Las URLs del `config.example.yaml` marcadas `VERIFICAR` son supuestas.
- ✅ Test con servidor HTTP local que simula un árbol de páginas y PDFs.

**M4 — Indexación y búsqueda híbrida**
- tsvector `spanish`, embeddings, `/api/search` con filtros, expansión con `sinonimos.yaml`.
- ✅ Una búsqueda coloquial (“ayuda alquiler jóvenes”) devuelve la fixture correspondiente en el top 3.

**M5 — Web**
- Portada, ficha con visor pdf.js, resaltado por `boxes`, enlace profundo por ancla y resaltado bidireccional.
- ✅ Test Playwright: abrir `/doc/{id}#{ancla}` muestra el rectángulo de resaltado en la página correcta.

**M6 — Worker, planificador y observabilidad**
- Cola en Postgres, reintentos con backoff, `scheduler` con los cron de `config.yaml`, logs estructurados JSON y métricas Prometheus (`docs_ingested_total`, `llm_tokens_total`, `citations_unverified_total`).

**Reglas generales**
- Nunca muestres en la web un punto de resumen sin cita verificada (salvo con el conmutador “mostrar no verificados”).
- Rastreo responsable: respeta `robots.txt`, identifica el User-Agent y no superes `rate_limit_rps`.
- Guarda siempre el enlace a la fuente oficial y la fecha de captura.
- Todo el texto de la interfaz, en español.

---

## Aviso legal

Los contenidos del BOE y del BOJA son documentos oficiales. Revisa sus condiciones de reutilización y cita siempre la fuente. Los resúmenes son automáticos y orientativos, **no constituyen asesoramiento jurídico** y el único texto con validez es el publicado en el diario oficial.
