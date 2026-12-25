import Link from "next/link";
import { notFound } from "next/navigation";
import TestTema from "../../../../../components/TestTema";
import { getIndex, getMaterial, getOposicion } from "../../../../../lib/data";

export const dynamicParams = false;

export function generateStaticParams() {
  const rutas = getIndex()
    .filter((d) => d.oposicion)
    .flatMap((d) =>
      getOposicion(d.id)
        .temas.filter((t) => t.material)
        .map((t) => ({ id: d.id, tema: t.codigo })),
    );
  // La exportación estática exige al menos una ruta.
  return rutas.length > 0 ? rutas : [{ id: "sin-oposiciones", tema: "0" }];
}

function cargar({ id, tema }) {
  const op = getOposicion(id);
  const t = op?.temas.find((x) => x.codigo === tema);
  const material = t?.material ? getMaterial(t.material) : null;
  return { op, t, material };
}

export async function generateMetadata({ params }) {
  const { t } = cargar(await params);
  if (!t) return { title: "Tema no encontrado · BOE·BOJA Claro" };
  return {
    title: `Tema ${t.numero}: ${t.texto.slice(0, 70)} · BOE·BOJA Claro`,
    description: `Esquema y test. ${t.texto.slice(0, 150)}`,
  };
}

/** Enlace al artículo en el texto consolidado del BOE. */
function fuente(ancla) {
  const [norma, bloque] = ancla.split("#");
  const articulo = /^a(\d+)(?:-?(bis|ter|quater))?/.exec(bloque);
  return {
    titulo: articulo ? `Art. ${articulo[1]}${articulo[2] ? ` ${articulo[2]}` : ""}` : "Ver la norma",
    url: `https://www.boe.es/buscar/act.php?id=${norma}#${bloque}`,
  };
}

function fuentesDe(citas) {
  return [...new Set(citas.map((c) => c.ancla))].map(fuente);
}

export default async function TemaPage({ params }) {
  const { op, t, material } = cargar(await params);
  if (!material) notFound();
  return (
    <main className="doc oposicion">
      <nav className="crumbs" aria-label="Migas de pan">
        <Link href={`/oposiciones/${op.doc_id}/#estudiar`}>
          ← {op.datos.denominacion.valor || op.title}
        </Link>
      </nav>
      <header className="doc-head">
        <p className="card-meta">{t.bloque}</p>
        <h1>Tema {t.numero}</h1>
        <p className="lead">{t.texto}</p>
      </header>
      <p className="notice">
        Material generado con IA a partir de la norma oficial. Puede contener errores: compruébalo en
        la fuente.
        {material.parcial &&
          " No cubre todo el tema: hay partes que no están en la legislación consolidada del BOE (doctrina, tratados o convenios)."}
        {material.pendiente_revision && " La norma ha cambiado después de prepararlo: está pendiente de revisar."}
      </p>

      <section aria-labelledby="esquema">
        <h2 id="esquema">Esquema</h2>
        <ol className="esquema">
          {material.esquema.map((p, i) => (
            <li key={i}>
              <h3>{p.titulo}</h3>
              <p>{p.texto}</p>
              {p.citas.map((c, j) => {
                const f = fuente(c.ancla);
                return (
                  <blockquote key={j}>
                    «{c.quote}»{" "}
                    <a className="chip" href={f.url} target="_blank" rel="noopener noreferrer">
                      {f.titulo} ↗
                    </a>
                  </blockquote>
                );
              })}
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="test">
        <h2 id="test">Test</h2>
        <TestTema preguntas={material.test.map((p) => ({ ...p, fuentes: fuentesDe(p.citas) }))} />
      </section>

      <section aria-labelledby="fuentes">
        <h2 id="fuentes">Normas para estudiar el tema</h2>
        <ul>
          {t.enlaces.map((e) => (
            <li key={e.ref}>
              {e.url ? (
                <a href={e.url} target="_blank" rel="noopener noreferrer">
                  {e.titulo}
                </a>
              ) : (
                e.titulo
              )}
              {e.articulos && ` Artículos ${e.articulos.replaceAll(",", ", ")}.`}
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
