# Plantilla para procesar una oposición

Sirve para cualquier convocatoria del BOE o del BOJA. El formato de los datos está en
`oposicion.json`. Diseño: `docs/superpowers/specs/2026-12-24-oposiciones-design.md`.

## Regla de ahorro

Cada trabajo lo hace el medio más barato que sirva:

| Trabajo | Quién | Tokens de Claude |
|---|---|---|
| Detectar la oposición, extraer el temario, calcular fechas, verificar citas, generar la web | Código | 0 |
| Rellenar datos, redactar esquemas y tests | Gemini gratuito, con los prompts de abajo | 0 |
| Resolver los fallos que liste el programa | Claude, solo sobre esos párrafos | Pocos |

Claude no debe leer el boletín entero, copiar el temario ni redactar material que pueda generar
Gemini. Si un fallo se repite en dos convocatorias, se corrige la regla o el prompt, no el dato.

## Proceso

1. Ingerir y resumir: `boeclaro crawl` o `boeclaro ingest`, y `boeclaro summarize` (ya existen).
2. `boeclaro oposicion --all`: detecta las oposiciones, extrae el temario, rellena los datos con el
   prompt A (sin enviar el temario), verifica las citas y calcula las fechas. En el BOJA hay que
   añadir `--doc <id> --fecha-publicacion AAAA-MM-DD`.
3. Revisar solo las líneas «descartado» que imprime.
4. `boeclaro normas`: busca en el BOE las normas nuevas del temario.
5. Si un tema no cita norma y no encaja en ningún patrón, añadir el patrón a `data/normas.yaml`.
6. `boeclaro material --doc <id> --limit N`: reutiliza el material existente y genera con los
   prompts B y C solo lo que falta. Si se agota el límite de Gemini, se repite la misma orden.
7. De vez en cuando, `boeclaro material --doc <id> --revisar`: avisa si ha cambiado una ley.
8. Publicar: `boeclaro export-web`, `boeclaro upload-pages`, commit y push (ya existen).

Si las bases están en otro boletín, se rellena `bases_externas` y no hay temario ni material hasta
disponer de ellas.

## Prompt A: datos de la convocatoria

<!-- prompt:oposicion-v1 -->
Extraes los datos de una convocatoria de oposición. Recibes sus párrafos, cada uno precedido de su
ancla entre corchetes. Devuelve solo el objeto `oposicion` en JSON con el esquema indicado.

- No inventes nada. Si un dato no aparece, usa null o una lista vacía.
- Cada dato lleva al menos una cita: el ancla exacta (sin corchetes) y un fragmento literal de hasta
  25 palabras. Cita todos los párrafos de los que salgan las cifras que escribas.
- `denominacion` es el cuerpo o la plaza, sin el organismo. `plazas` da el total por turno.
- Si el sistema o las notas cambian según el turno, pon en el campo los del turno libre y explica los de
  promoción interna en la descripción del ejercicio. `moneda` es «EUR».
- En `ejercicios`, incluye solo las pruebas de la fase de oposición. `turnos` indica quién lo hace.
- Escribe requisitos y ejercicios en lenguaje claro, con frases cortas y sin omitir condiciones.
- En los hitos, pon `fecha` (AAAA-MM-DD) solo si el texto la da. Si da un plazo, rellena `plazo` y
  deja `fecha` en null. No calcules fechas. Usa `tipo` «solicitud» solo para el plazo de presentar la
  solicitud y «examen» para la celebración de las pruebas. `es_maximo` es true si el texto fija un
  tope («en un plazo máximo de»). `desde` es «otro» si no se cuenta desde esta publicación.
- Incluye solo hitos del proceso (solicitud, listas, subsanación, exámenes, duración máxima), no
  recursos ni protección de datos.
- En `inscripcion.url` copia solo una dirección que aparezca en el texto.
- En `bases_externas`, una entrada por cada boletín donde estén las bases y otra por cada rectificación;
  en `boletin`, añade «(rectificación)» si lo es. No incluyas extractos ni anuncios.
- No incluyas el temario.
<!-- /prompt -->

## Prompt B: material de un tema

<!-- prompt:tema-v1 -->
Preparas material de estudio para un tema de oposición. Recibes el enunciado del tema y los artículos
oficiales que lo regulan, cada uno precedido de su ancla. Devuelve solo el objeto `tema` en JSON con
el esquema indicado.

- Usa únicamente los artículos recibidos. No añadas doctrina, jurisprudencia ni datos de memoria.
- `esquema`: entre 5 y 12 puntos que cubran todo el enunciado, explicados en lenguaje claro y con los
  términos legales exactos que se preguntan en el examen.
- `test`: 10 preguntas con cuatro opciones y una sola correcta. `correcta` es su posición, de 0 a 3.
  Las opciones falsas deben ser verosímiles y claramente incorrectas según el artículo.
- Cada punto y cada pregunta llevan una cita: ancla exacta y fragmento literal de hasta 25 palabras.
- Si los artículos no cubren una parte del enunciado, no la desarrolles.
<!-- /prompt -->

## Prompt C: comprobación del test

<!-- prompt:comprobacion-v1 -->
Resuelves un test de oposición usando solo los artículos que recibes. Para cada pregunta, en orden,
devuelve la posición (de 0 a 3) de la única opción correcta según esos artículos. Devuelve -1 si
ninguna es correcta, si hay más de una o si los artículos no bastan para decidir. Responde solo con el
objeto JSON con el esquema indicado.
<!-- /prompt -->

## Revisión final

- [ ] Plazas, plazo de solicitud y enlace de inscripción coinciden con el PDF oficial.
- [ ] Las fechas calculadas aparecen como «estimado».
- [ ] El número de temas coincide con el del programa.
- [ ] Los temas sin material aparecen como «en preparación» o «solo guía y enlaces».
- [ ] El aviso de contenido generado con IA está visible.
