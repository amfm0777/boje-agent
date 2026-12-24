# Apartado de oposiciones: diseño

Fecha: 2026-12-24. Estado: aprobado por el usuario el 2026-12-24.

## Intención

Cuando un documento del BOE o del BOJA convoca una oposición, la web ofrece un apartado propio con
calendario, requisitos, enlace de inscripción y recursos de estudio. El motivo, en palabras del
usuario: «para que el usuario tenga los recursos necesarios para estudiar las oposiciones».

## Objetivos

- Detectar las convocatorias de oposición y enlazar cada una con su apartado «Preparar esta
  oposición».
- Mostrar calendario, requisitos, inscripción y estudio, con cada dato enlazado a su párrafo.
- Dar material de estudio por tema: esquema explicado y test con soluciones.
- Reutilizar el material de un tema en otras oposiciones que pidan lo mismo.

## Fuera de alcance

- Temas completos redactados (posible ampliación posterior).
- Cuentas de usuario, progreso guardado, avisos por correo y simulacros cronometrados.
- Rellenar o enviar solicitudes en nombre del usuario.
- Premios, nombramientos y concursos de méritos o de provisión de puestos sin fase de oposición.

## Lo que no puede pasar

- Mostrar una fecha de examen, un requisito o un enlace de inscripción que no salga de una fuente
  oficial.
- Presentar una fecha calculada como si fuera confirmada.
- Publicar material sin cita verificada o sin avisar de que lo ha generado una IA.
- Reproducir convenios o códigos sin fuente oficial abierta (por ejemplo, códigos de la OMI).

## Situación actual

- La web tiene 18 documentos. Tres son oposiciones:

| Documento | Convoca | Contenido | Plazo de solicitud |
|---|---|---|---|
| BOE-A-2026-26057 | Cuerpo Especial Facultativo de Marina Civil, 25 + 5 plazas | Bases completas y 118 temas (17 comunes y 101 específicos) | 20 días hábiles desde el 11-12-2026; estimado hasta el 13-1-2027 |
| BOE-A-2026-26063 | Cortes de la Frontera, 2 plazas | Anuncio de una página; bases en el BOP de Málaga n.º 225 | 20 días hábiles desde el 11-12-2026; estimado hasta el 13-1-2027 |
| BOE-A-2026-25329 | Mijas, 1 plaza (concurso-oposición) | Anuncio de una página; bases en el BOP de Málaga n.º 135 y rectificaciones | 10 días hábiles desde el 2-12-2026; ya vencido según la estimación |

- `tipo = convocatoria` del resumen también incluye premios y concursos de méritos, así que no
  sirve para detectar oposiciones.
- La verificación de citas existente (`agent/verify.py`, rapidfuzz ≥ 85) trabaja con anclas de
  párrafo y se puede reutilizar con anclas de artículo.
- La API de legislación consolidada del BOE devuelve metadatos, índice y texto de cada artículo.
  Comprobado el 2026-12-24 con la Constitución (`BOE-A-1978-31229`, bloque `a1`).

## Enfoques considerados

1. **Guía y enlaces.** Temario con enlaces a la norma. Rápido y fiable, pero deja al usuario la
   preparación de los temas.
2. **Guía y material por tema (elegido por el usuario).** Añade esquema y test con citas
   verificadas, publicados por tandas.
3. **Temas completos.** Más de 100 temas largos: más verificación, más riesgo de errores y más
   mantenimiento cuando cambia una ley.

## Fases

Cada fase se publica y se prueba por separado, en el orden aprobado por el usuario.

### Fase 1. Apartado y guía

**Detección.** Una regla sin IA marca un documento como oposición si convoca plazas y menciona
«oposición», «concurso-oposición» o «proceso selectivo» como sistema de selección. El título de
sección «Oposiciones y concursos» no cuenta, porque también encabeza los concursos de méritos. La
regla debe tolerar guiones perdidos al extraer el PDF (Mijas dice «concursooposición»). Los casos de
prueba son los 18 documentos actuales: deben salir exactamente los tres de la tabla. Una corrección
manual por documento permite forzar o excluir.

**Datos de la oposición.** Se guardan en un JSON por documento:

- Cuerpo o plaza, organismo, plazas por turno, sistema de selección, titulación y tasa.
- Requisitos, separados entre generales, titulación y promoción interna.
- Ejercicios: descripción, duración, nota máxima y mínima.
- Hitos del calendario.
- Enlace de inscripción.
- Temario: bloque, número y enunciado literal de cada tema.
- Bases externas: boletín, número y fecha, cuando el documento remite a otro.

Los datos se extraen con el modelo configurado (hoy, Gemini gratuito) o se importan redactados en
local, como los resúmenes. Cada dato lleva cita; el que no la supera no se publica. El temario se
extrae con reglas, porque debe ser literal: hay que unir temas partidos en varios párrafos (por
ejemplo, los temas 3 y 9 de las materias específicas) y comprobar que la numeración no tiene huecos.

**Calendario.** Cada hito tiene uno de estos estados:

- *Confirmado*: la fecha aparece en un boletín.
- *Estimado*: la calculamos a partir de un plazo («veinte días hábiles», «máximo de cuatro meses»).
  Se muestra con la palabra «estimado» y el párrafo de origen.
- *Pendiente*: aún no hay fecha ni plazo calculable.

El cálculo de días hábiles excluye sábados, domingos y festivos nacionales, tomados de una lista
versionada por año. Los festivos autonómicos y locales no se descuentan, y la web lo advierte. Si
falta la lista de un año, el hito queda pendiente en vez de calcularse mal.

**Inscripción.** El botón usa solo una dirección que aparezca en el documento. Para Marina Civil es
`ips.redsara.es/IPSC/secure/buscarConvocatorias`. Si no hay dirección, se explica dónde están las
bases. Vencido el plazo, el botón se sustituye por «Plazo cerrado», o por «Plazo probablemente
cerrado» si la fecha era estimada. La comparación se hace en el navegador, porque la web es estática.

**Temario con fuentes.** Cada tema enlaza a las normas que cita, resueltas a su identificador del
BOE. Una tabla versionada relaciona norma e identificador, y cada entrada se comprueba contra el
título que devuelve la API. Los temas que no nombran la norma (por ejemplo, «El acto
administrativo») reciben una propuesta revisada en esa misma tabla. Los reglamentos europeos
enlazan a EUR-Lex. Un tema sin fuente abierta lo dice expresamente.

**Web.**

- Botón «Preparar esta oposición» en la tarjeta de portada y en la ficha del documento.
- Filtro «Oposiciones» en la portada.
- `/oposiciones/<id>/`, con las secciones Calendario, Requisitos, Inscribirse y Estudiar.
- Los avisos de una página muestran lo que se sabe y remiten a las bases en el BOP.

```
Cuerpo Especial Facultativo de Marina Civil
25 plazas libres + 5 de promoción interna · BOE 11-12-2026
[Calendario] [Requisitos] [Inscribirse ↗] [Estudiar]

Calendario
  11 dic 2026   Convocatoria publicada              Confirmado
  13 ene 2027   Fin del plazo de solicitud          Estimado  ¶ p6-5
  11 abr 2027   Fecha límite del primer ejercicio   Estimado  ¶ p15-4

Estudiar
  Cómo es el examen: 4 ejercicios (turno libre)
  Materias comunes (17)
    1. La Constitución Española…   esquema · test · fuentes
  Materias específicas (101)
    1. Ley 14/2014…                en preparación · fuentes
```

### Fase 2. Material de estudio por tandas

Para cada tema con norma en la legislación consolidada:

1. Se descargan los artículos pertinentes por la API, con las reglas de rastreo actuales
   (`Fetcher`, una petición por segundo) y caché local. Se guarda la fecha de versión de cada uno.
2. El modelo redacta un esquema explicado y un test de 10 preguntas con cuatro opciones, solución y
   explicación, usando solo esos artículos.
3. Cada punto y cada pregunta citan un artículo con ancla `<id de la norma>#<bloque>`. Lo que no
   verifica se descarta. Un tema se publica con al menos 5 puntos y 5 preguntas válidos.

La cita verificada demuestra que el texto existe en la norma, no que la respuesta marcada sea
correcta. Por eso hay una segunda pasada: el modelo contesta cada pregunta viendo solo el artículo
citado y sin la solución, y se descarta la pregunta si no coincide. Además, se revisa a mano la
primera tanda completa antes de publicarla.

El material se guarda por tema y normas, no por oposición, para poder reutilizarlo, y se versiona en
el repositorio. Un cambio en la fecha de versión de un artículo marca el tema como «pendiente de
revisar».

- Primera tanda: los temas comunes 1, 6, 7 y 8.
- Después, el resto de los comunes y los específicos basados en leyes y reales decretos españoles.
- Los temas basados solo en convenios internacionales o códigos de la OMI quedan con guía y enlaces.

Página de cada tema: `/oposiciones/<id>/tema/<bloque>-<n>/`. El test se corrige en el navegador y no
guarda datos. Todas llevan el aviso «Material generado con IA a partir de la norma oficial. Puede
contener errores: compruébalo en la fuente».

### Fase 3. BOP de Málaga

Localizar y leer las bases citadas en los anuncios de una página, empezando por Cortes de la
Frontera y Mijas, y aplicarles las fases 1 y 2. Antes de programar hay que comprobar robots.txt, las
condiciones de uso y si los PDF tienen texto. Si no se permite el rastreo, se admiten las bases
descargadas a mano. El detalle de esta fase se diseña al llegar a ella.

## Restricciones

- Gasto mínimo de tokens de Claude, por petición del usuario: cada convocatoria sigue la plantilla
  `data/plantillas/oposicion.md`. El código lee de ahí los prompts, sin copiarlos.
- Reglas del proyecto: tipos y mypy estricto, Ruff, pytest, interfaz en español y errores visibles.
- Sin coste: Gemini gratuito y Cloudflare Pages. Un corte por límite de uso debe poder reanudarse
  sin repetir los temas ya hechos.
- Web estática: los datos se generan con `boeclaro export-web`.
- Los tests no llaman a la red ni a un modelo real.

## Pruebas de aceptación

- Fase 1: detección correcta en los 18 documentos; 118 temas de Marina Civil sin huecos; plazo
  estimado 13-1-2027; ningún dato publicado sin cita válida; compilación de la web y revisión en
  navegador a ancho de móvil y escritorio.
- Fase 2: se descartan las preguntas con cita falsa o respuesta discrepante; un corte a mitad de
  tanda se reanuda; la primera tanda está revisada a mano.

## Decisiones propias, para que el usuario las corrija

- Tests de 10 preguntas con cuatro opciones, como el primer ejercicio de Marina Civil.
- Empezar por los temas comunes 1, 6, 7 y 8, por ser habituales en otras oposiciones.
- Mantener visibles las oposiciones con plazo vencido, marcadas, porque el material sigue sirviendo.
- No descontar festivos autonómicos ni locales, y avisarlo.

## A criterio de quien lo construya

Nombres de módulos y órdenes, formato exacto de los JSON, estilos y organización de componentes,
siguiendo los patrones actuales del repositorio.
