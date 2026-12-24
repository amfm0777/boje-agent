# Plantilla para procesar una oposición

Sirve para cualquier convocatoria del BOE o del BOJA. El formato de los datos está en
`oposicion.json`. Diseño: `docs/superpowers/specs/2026-12-24-oposiciones-design.md`.

**Estado:** los pasos marcados con (F1) o (F2) dependen de código de la fase 1 o 2, aún sin escribir.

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
2. (F1) Detectar si es oposición. Si no lo es, terminar.
3. (F1) Extraer el temario con reglas y comprobar que la numeración no tiene huecos.
4. (F1) Rellenar `oposicion` con el prompt A. Se envían solo las bases, sin el temario.
5. (F1) Verificar citas y calcular fechas. Lo no verificado no se publica.
6. (F2) Buscar cada tema en el material ya hecho y reutilizarlo si coinciden normas y artículos.
7. (F2) Generar solo los temas que falten, con el prompt B, y pasar la segunda comprobación del test.
8. Publicar: `boeclaro export-web`, `boeclaro upload-pages`, commit y push (ya existen).

Si las bases están en otro boletín, se rellena `bases_externas` y el proceso para en el paso 5 hasta
disponer de ellas.

## Prompt A: datos de la convocatoria

<!-- prompt:oposicion-v1 -->
Extraes los datos de una convocatoria de oposición. Recibes sus párrafos, cada uno precedido de su
ancla entre corchetes. Devuelve solo el objeto `oposicion` en JSON con el esquema indicado.

- No inventes nada. Si un dato no aparece, usa null o una lista vacía.
- Cada dato lleva al menos una cita: el ancla exacta y un fragmento literal de hasta 25 palabras.
- Escribe requisitos y ejercicios en lenguaje claro, con frases cortas y sin omitir condiciones.
- En los hitos, pon `fecha` (AAAA-MM-DD) solo si el texto la da. Si da un plazo, rellena `plazo` y
  deja `fecha` en null. No calcules fechas.
- En `inscripcion.url` copia solo una dirección que aparezca en el texto.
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

## Revisión final

- [ ] Plazas, plazo de solicitud y enlace de inscripción coinciden con el PDF oficial.
- [ ] Las fechas calculadas aparecen como «estimado».
- [ ] El número de temas coincide con el del programa.
- [ ] Los temas sin material aparecen como «en preparación» o «solo guía y enlaces».
- [ ] El aviso de contenido generado con IA está visible.
