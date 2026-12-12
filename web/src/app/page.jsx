import PayPalDonate from "../components/PayPalDonate";
import Link from "next/link";
import { getIndex } from "../lib/data";

const SOURCES = [
  { id: "BOE", name: "Boletín Oficial del Estado" },
  { id: "BOJA", name: "Boletín Oficial de la Junta de Andalucía" },
];

function DocCard({ doc }) {
  const summary = doc.summary;
  return (
    <article className="card">
      <p className="card-meta">
        <span className={`badge badge-${doc.source.toLowerCase()}`}>{doc.source}</span>
        {summary && <span className="badge badge-tipo">{summary.tipo}</span>}
        <span>{doc.id}</span>
      </p>
      <h3>
        <Link href={`/doc/${doc.id}/`}>{summary ? summary.titulo_llano : doc.title}</Link>
      </h3>
      {summary ? (
        <p>{summary.en_una_frase}</p>
      ) : (
        <p className="muted">Resumen en lenguaje claro pendiente. Ya puedes leer el texto por párrafos.</p>
      )}
      <p className="card-foot">
        {doc.pages} {doc.pages === 1 ? "página" : "páginas"} · {doc.paragraphs} párrafos
        {doc.url && (
          <>
            {" · "}
            <a href={doc.url} target="_blank" rel="noopener noreferrer">
              PDF oficial
            </a>
          </>
        )}
      </p>
    </article>
  );
}

export default function Home() {
  const docs = getIndex();
  return (
    <main className="home">
      <section className="hero">
        <h1>BOE·BOJA Claro</h1>
        <p>
          Los boletines oficiales explicados en lenguaje claro, con cada frase enlazada al párrafo
          exacto del documento original.
        </p>
        <p className="muted">El buscador llegará en una próxima versión. Esta es una vista previa.</p>
      </section>

      {docs.length === 0 && <p>Todavía no hay documentos publicados.</p>}

      {SOURCES.map((source) => {
        const list = docs.filter((d) => d.source === source.id);
        if (list.length === 0) return null;
        return (
          <section key={source.id} aria-labelledby={`h-${source.id}`}>
            <h2 id={`h-${source.id}`}>{source.name}</h2>
            <div className="cards">
              {list.map((doc) => (
                <DocCard key={doc.id} doc={doc} />
              ))}
            </div>
          </section>
        );
      })}

      <PayPalDonate />
    </main>
  );
}
