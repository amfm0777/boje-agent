# Oposiciones, fase 1: plan de implementación

> **Para agentes:** sub-skill obligatoria: superpowers:executing-plans, tarea a tarea.

**Objetivo:** cada convocatoria de oposición tiene en la web calendario, requisitos, inscripción y
temario con enlaces, generados con código y Gemini.

**Arquitectura:** reglas para detectar, extraer el temario, calcular fechas y resolver normas; el
LLM solo rellena `DatosOposicion` y cada dato se verifica contra su párrafo. `export-web` publica
`oposiciones/<id>.json` y Next.js genera `/oposiciones/<id>/`.

**Tecnología:** Python 3.12, pydantic, rapidfuzz, httpx, typer; Next.js 16 en exportación estática.

**Diseño:** `docs/superpowers/specs/2026-12-24-oposiciones-design.md`

## Restricciones globales

- Ruff, mypy estricto y pytest sin red ni LLM real. Interfaz en español.
- Ningún dato sin cita válida; fecha calculada siempre «estimado»; ninguna URL inventada.
- Los prompts se leen de `data/plantillas/oposicion.md` (marcas `<!-- prompt:NOMBRE -->`).

## Atención en la revisión

- El LLM cita bien, pero cambia un número: el dato se descarta (tarea 3).
- Un nombramiento o lista de admitidos menciona «concurso-oposición»: no se detecta (tarea 1).
- Numeración del temario con huecos: error visible, no temario incompleto (tarea 1).
- Plazo que cruza un año sin festivos cargados: hito pendiente (tarea 2).
- Norma autonómica con el mismo número que la estatal: no se enlaza (tarea 4).

### Tarea 1: detección y temario

Crear `backend/boeclaro/agent/temario.py`: `es_oposicion(document) -> bool`,
`extract_temario(document) -> list[Tema]`, `Tema(bloque, numero, texto, anchor)`, `TemarioError`.

- Detección: el título contiene «convoca» y no «nombra», «relación» ni «lista»; el texto habla de
  plazas y de un «sistema de oposición», «concurso-oposición» o «concursooposición». No basta
  «proceso selectivo»: tres concursos de méritos del SAS lo usan. «Oposición» también aparece como
  derecho de oposición de protección de datos.
- Temario: empieza en un párrafo «Programa» o «Temario» y acaba en el siguiente «ANEXO». Un tema
  nuevo es el número anterior + 1, o 1 tras un encabezado de bloque; lo demás continúa el anterior.

- [ ] Tests: los 18 documentos publicados dan exactamente BOE-A-2026-26057, 26063 y 25329; Marina
  Civil da 17 + 101 temas; el tema específico 9 empieza por «Estructura y competencias de la
  Administración marítima (1):»; un hueco lanza `TemarioError`; un nombramiento da `False`.
- [ ] Implementar, tests en verde y commit.

### Tarea 2: calendario

Crear `backend/boeclaro/agent/calendario.py` y `data/festivos.yaml`: `load_festivos(path)`,
`fin_de_plazo(inicio, cantidad, unidad, festivos) -> date | None`.

- Festivos nacionales de 2027: contrastarlos con la resolución de 8-10-2026 (BOE de 13-10-2026).

- [ ] Tests: 20 días hábiles desde 2026-12-11 → 2027-01-13; 4 meses → 2027-04-11; 1 mes desde
  2027-01-31 → 2027-02-28; año sin lista → `None`.
- [ ] Implementar, tests en verde y commit.

### Tarea 3: datos con LLM y verificación

Crear `backend/boeclaro/agent/oposicion.py`: `DatosOposicion` (esquema de
`data/plantillas/oposicion.json`, más `hitos[].tipo`: solicitud, examen u otro; actualizar la
plantilla), `Oposicion` (guardado), `verificar(datos, document) -> DatosOposicion`,
`resolver_hitos(...)`, `load_prompt(path, name)`, `Extractor(client, llm, prompt).run(document)`.
Añadir `save_oposicion` y `get_oposicion` a `LocalStore`, y
`boeclaro oposicion --doc/--all/--force/--file/--fecha-publicacion`.

- Publicación en el BOE: sale de la URL del PDF (`/dias/AAAA/MM/DD/`). La del BOJA no la lleva: sin
  `--fecha-publicacion`, sus hitos calculados quedan pendientes.
- Además de la cita, los números, fechas y URL deben aparecer en el párrafo citado.

- [ ] Tests: cita falsa, número o URL que no está en el párrafo → fuera; reintento con JSON no
  válido; el temario no se envía al LLM; orden CLI con cliente falso.
- [ ] Implementar, tests en verde y commit.

### Tarea 4: normas del temario

Crear `backend/boeclaro/agent/normas.py` y `data/normas.yaml`: `referencias(texto) -> list[str]`,
`enlaces(texto, tabla) -> list[Enlace]`, `buscar_norma(fetcher, ref) -> Norma | None`; orden
`boeclaro normas`, que completa la tabla con la API y comprueba los títulos.

- Búsqueda comprobada: `GET https://www.boe.es/datosabiertos/api/legislacion-consolidada` con
  `Accept: application/json`, `limit` y
  `query={"query":{"query_string":{"query":"numero_oficial:\"875/2014\" and rango@codigo:1340"}}}`.
  Devuelve `data[]` con `identificador`, `titulo`, `ambito.codigo` («1» = estatal) y
  `url_html_consolidada`; sin resultados, `data` es `""`. Ley = 1300, Real Decreto = 1340.
- Hay que filtrar por ámbito estatal: «14/2014» devuelve antes leyes autonómicas.
- Las órdenes («FOM/2472/2006») no se encuentran por título; probar por `numero_oficial`.
- Reglamentos UE: `https://eur-lex.europa.eu/eli/reg/AAAA/N/oj`. EUR-Lex responde 202 a clientes
  automáticos, así que esos enlaces se comprueban a mano en el navegador.
- Temas sin norma citada: palabras clave en `normas.yaml` (por ejemplo, «acto administrativo» →
  Ley 39/2015), con el identificador siempre comprobado contra la API.

- [ ] Tests: «Ley 14/2014» se resuelve a la estatal; reglamento UE a ELI de EUR-Lex; tema sin norma
  se enlaza por palabra clave; título que no coincide → error.
- [ ] Implementar, tests en verde y commit.

### Tarea 5: exportación y web

Modificar `backend/boeclaro/export_web.py` y `web/`: `oposiciones/<id>.json`, campo `oposicion` en el
índice, ruta `web/src/app/oposiciones/[id]/page.jsx`, botón «Preparar esta oposición» en
`DocBrowser.jsx` y `DocViewer.jsx`, y filtro «Oposiciones». Estado del plazo calculado en el navegador.

- [ ] Tests de exportación; `npm run build`; revisión en navegador a 375 y 1280 px.
- [ ] Generar los tres casos reales con Gemini, comparar con el PDF, actualizar Estado y publicar.
