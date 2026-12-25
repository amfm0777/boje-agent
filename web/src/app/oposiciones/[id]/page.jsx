import Link from "next/link";
import { notFound } from "next/navigation";
import PlazoInscripcion from "../../../components/PlazoInscripcion";
import { getIndex, getOposicion } from "../../../lib/data";

export const dynamicParams = false;

const TURNO = { libre: "turno libre", interna: "promoción interna", discapacidad: "reserva por discapacidad" };
const GRUPOS = [
  ["general", "Requisitos generales"],
  ["titulacion", "Titulación"],
  ["promocion_interna", "Solo para promoción interna"],
];
const ESTADO = { confirmado: "Confirmado", estimado: "Estimado", pendiente: "Sin fecha todavía" };

export function generateStaticParams() {
  const ids = getIndex()
    .filter((d) => d.oposicion)
    .map((d) => ({ id: d.id }));
  // La exportación estática exige al menos una ruta.
  return ids.length > 0 ? ids : [{ id: "sin-oposiciones" }];
}

export async function generateMetadata({ params }) {
  const op = getOposicion((await params).id);
  if (!op) return { title: "Oposición no encontrada · BOE·BOJA Claro" };
  const nombre = op.datos.denominacion.valor || op.title;
  return {
    title: `Oposición: ${nombre.slice(0, 80)} · BOE·BOJA Claro`,
    description: `Calendario, requisitos, inscripción y temario. ${op.title}`,
  };
}

function fechaLarga(iso) {
  return new Intl.DateTimeFormat("es-ES", { dateStyle: "long", timeZone: "UTC" }).format(
    new Date(`${iso}T00:00:00Z`),
  );
}

function numero(n) {
  return new Intl.NumberFormat("es-ES", { maximumFractionDigits: 2 }).format(n);
}

/** Enlaces al párrafo del boletín del que sale cada dato. */
function Citas({ id, citas }) {
  const anclas = [...new Set((citas ?? []).map((c) => c.ancla.split("#")[1]))];
  return anclas.map((a) => (
    <Link key={a} className="chip" href={`/doc/${id}/#${a}`} aria-label={`Ver el párrafo ${a} del boletín`}>
      ¶ {a}
    </Link>
  ));
}

function Tema({ op, tema }) {
  return (
    <li value={tema.numero}>
      <p className="tema-texto">{tema.texto}</p>
      <p className="tema-pie">
        {tema.material ? (
          <Link className="boton boton-mini" href={`/oposiciones/${op.doc_id}/tema/${tema.codigo}/`}>
            Estudiar: esquema y test
          </Link>
        ) : (
          <span className="badge">{tema.previsto ? "En preparación" : "Solo fuentes"}</span>
        )}
        {tema.enlaces.map((e) =>
          e.url ? (
            <a key={e.ref} href={e.url} title={e.titulo} target="_blank" rel="noopener noreferrer">
              {e.ref} ↗
            </a>
          ) : (
            <span key={e.ref} className="muted">
              {e.ref} (sin enlace directo)
            </span>
          ),
        )}
        {tema.enlaces.length === 0 && (
          <span className="muted">No hemos encontrado una fuente oficial abierta en español.</span>
        )}
      </p>
    </li>
  );
}

export default async function OposicionPage({ params }) {
  const op = getOposicion((await params).id);
  if (!op) notFound();
  const { datos, temas, hitos } = op;
  const id = op.doc_id;
  const fin = hitos.find((h) => h.tipo === "solicitud" && h.fecha);
  const bloques = [...new Set(temas.map((t) => t.bloque_ord))].map((o) =>
    temas.filter((t) => t.bloque_ord === o),
  );
  const conMaterial = temas.filter((t) => t.material).length;
  const estimados = hitos.some((h) => h.estado === "estimado");

  return (
    <main className="doc oposicion">
      <nav className="crumbs" aria-label="Migas de pan">
        <Link href="/">← Inicio</Link>
      </nav>
      <header className="doc-head">
        <p className="card-meta">
          <span className={`badge badge-${op.source.toLowerCase()}`}>{op.source}</span>
          <span className="badge badge-tipo">
            {datos.sistema.valor === "oposicion" ? "Oposición" : "Concurso-oposición"}
          </span>
          <Link href={`/doc/${id}/`}>{id}</Link>
        </p>
        <h1>{datos.denominacion.valor || op.title}</h1>
        {datos.organismo.valor && <p className="lead">{datos.organismo.valor}</p>}
        <ul className="plazas">
          {datos.plazas.map((p) => (
            <li key={p.turno}>
              <strong>{p.numero}</strong> {p.numero === 1 ? "plaza" : "plazas"} · {TURNO[p.turno]}{" "}
              <Citas id={id} citas={p.citas} />
            </li>
          ))}
        </ul>
        <nav className="indice" aria-label="Secciones">
          <a href="#calendario">Calendario</a>
          <a href="#requisitos">Requisitos</a>
          <a href="#inscripcion">Inscribirse</a>
          <a href="#estudiar">Estudiar</a>
        </nav>
      </header>

      {datos.bases_externas.length > 0 && (
        <div className="notice">
          <p>
            <strong>Este anuncio es solo un aviso.</strong> Las bases completas, con requisitos, temario y
            forma de inscribirse, están en:
          </p>
          <ul>
            {datos.bases_externas.map((b) => (
              <li key={`${b.boletin}-${b.numero}`}>
                {b.boletin}
                {b.numero && `, número ${b.numero}`}
                {b.fecha && `, de ${fechaLarga(b.fecha)}`} <Citas id={id} citas={b.citas} />
              </li>
            ))}
          </ul>
        </div>
      )}

      <section aria-labelledby="calendario">
        <h2 id="calendario">Calendario</h2>
        <ul className="hitos">
          {hitos.map((h, i) => (
            <li key={i} className={`hito hito-${h.estado}`}>
              <span className="hito-fecha">
                {h.fecha ? (
                  <>
                    {h.es_maximo ? "Como tarde, el " : h.tipo === "solicitud" ? "Hasta el " : ""}
                    <time dateTime={h.fecha}>{fechaLarga(h.fecha)}</time>
                  </>
                ) : (
                  "Por determinar"
                )}
              </span>
              <span>
                {h.que} <span className={`badge badge-${h.estado}`}>{ESTADO[h.estado]}</span>{" "}
                <Citas id={id} citas={h.citas} />
              </span>
            </li>
          ))}
        </ul>
        {estimados && (
          <p className="muted">
            Las fechas estimadas las calculamos nosotros a partir de los plazos del boletín y solo
            descuentan los festivos nacionales. Confírmalas en la web del organismo.
          </p>
        )}
      </section>

      <section aria-labelledby="requisitos">
        <h2 id="requisitos">Requisitos</h2>
        {datos.requisitos.length === 0 && <p>Este anuncio no los detalla: consulta las bases.</p>}
        {GRUPOS.map(([grupo, titulo]) => {
          const items = datos.requisitos.filter((r) => r.grupo === grupo);
          if (items.length === 0) return null;
          return (
            <div key={grupo}>
              <h3>{titulo}</h3>
              <ul className="points">
                {items.map((r, i) => (
                  <li key={i} className="point">
                    {r.texto} <Citas id={id} citas={r.citas} />
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </section>

      <section aria-labelledby="inscripcion">
        <h2 id="inscripcion">Inscribirse</h2>
        <p>
          <PlazoInscripcion url={datos.inscripcion.url} fin={fin?.fecha} estimado={fin?.estado === "estimado"} />
        </p>
        {datos.inscripcion.instrucciones && (
          <p>
            {datos.inscripcion.instrucciones} <Citas id={id} citas={datos.inscripcion.citas} />
          </p>
        )}
        {!datos.inscripcion.url && (
          <p>El anuncio no da una dirección para inscribirse: consulta las bases y la sede del organismo.</p>
        )}
        {datos.tasas.length > 0 && (
          <ul className="points">
            {datos.tasas.map((t, i) => (
              <li key={i} className="point">
                <strong>Tasa{t.turno && ` (${TURNO[t.turno] ?? t.turno})`}:</strong> {numero(t.importe)}{" "}
                {t.moneda === "EUR" ? "€" : t.moneda} <Citas id={id} citas={t.citas} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="estudiar">
        <h2 id="estudiar">Estudiar</h2>
        {datos.ejercicios.length > 0 && (
          <>
            <h3>Cómo es el examen</h3>
            <ol className="ejercicios">
              {datos.ejercicios.map((e, i) => (
                <li key={i} value={e.numero}>
                  {e.descripcion}{" "}
                  <span className="muted">
                    {[
                      e.turnos.length > 0 && e.turnos.map((t) => TURNO[t]).join(" y "),
                      e.duracion && `duración: ${e.duracion}`,
                      e.nota_maxima != null && `máximo ${numero(e.nota_maxima)} puntos`,
                      e.nota_minima != null && `mínimo ${numero(e.nota_minima)} para aprobar`,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>{" "}
                  <Citas id={id} citas={e.citas} />
                </li>
              ))}
            </ol>
          </>
        )}
        {temas.length === 0 ? (
          <p>El temario está en las bases, que este anuncio no incluye.</p>
        ) : (
          <>
            <h3>Temario ({temas.length} temas)</h3>
            <p className="muted">
              {conMaterial > 0
                ? `${conMaterial} ${conMaterial === 1 ? "tema tiene" : "temas tienen"} ya esquema y test. Iremos añadiendo más.`
                : "Cada tema enlaza a su norma oficial. Los esquemas y tests están en preparación."}
            </p>
            {bloques.map((lista) => (
              <details key={lista[0].bloque_ord} className="ficha" open={lista[0].bloque_ord === 1}>
                <summary>
                  {lista[0].bloque} ({lista.length})
                </summary>
                <ol className="temas">
                  {lista.map((t) => (
                    <Tema key={t.codigo} op={op} tema={t} />
                  ))}
                </ol>
              </details>
            ))}
          </>
        )}
      </section>
    </main>
  );
}
