"use client";

import Link from "next/link";
import { useDeferredValue, useMemo, useState } from "react";
import PlazoInscripcion from "./PlazoInscripcion";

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
        {doc.oposicion && <span className="badge badge-oposicion">oposición</span>}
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
      {doc.oposicion && (
        <p className="card-oposicion">
          <Link className="boton boton-mini" href={`/oposiciones/${doc.id}/`}>
            Preparar esta oposición
          </Link>
          <PlazoInscripcion
            compacto
            fin={doc.oposicion.fin_solicitud}
            estimado={doc.oposicion.fin_estimado}
          />
        </p>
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

// Minúsculas y sin tildes: "convocatoria" encuentra "Convocatória" y "andalucia" "Andalucía".
export function normalize(text) {
  return (text || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

function haystack(doc) {
  const s = doc.summary;
  return normalize(
    [doc.id, doc.source, doc.title, s?.titulo_llano, s?.en_una_frase, s?.tipo, doc.oposicion && "oposición oposiciones"].join(
      " ",
    ),
  );
}

export default function DocBrowser({ docs }) {
  const [query, setQuery] = useState("");
  const [source, setSource] = useState("todos");
  const [soloOposiciones, setSoloOposiciones] = useState(false);
  const deferred = useDeferredValue(query);
  const indexed = useMemo(() => docs.map((doc) => ({ doc, text: haystack(doc) })), [docs]);

  const terms = normalize(deferred).split(/\s+/).filter(Boolean);
  const visible = indexed
    .filter(({ doc }) => !soloOposiciones || doc.oposicion)
    .filter(({ doc }) => source === "todos" || doc.source === source)
    .filter(({ text }) => terms.every((t) => text.includes(t)))
    .map(({ doc }) => doc);

  return (
    <>
      <form className="search" role="search" onSubmit={(e) => e.preventDefault()}>
        <label htmlFor="q">Buscar en los documentos</label>
        <div className="search-row">
          <input
            id="q"
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ej.: becas, oposiciones, Universidad de Huelva, BOE-A-2026-26020"
            autoComplete="off"
          />
          <select
            aria-label="Boletín"
            value={source}
            onChange={(e) => setSource(e.target.value)}
          >
            <option value="todos">Todos los boletines</option>
            {SOURCES.map((s) => (
              <option key={s.id} value={s.id}>
                {s.id}
              </option>
            ))}
          </select>
        </div>
        <label className="toggle">
          <input
            type="checkbox"
            checked={soloOposiciones}
            onChange={(e) => setSoloOposiciones(e.target.checked)}
          />{" "}
          Solo oposiciones
        </label>
        <p className="muted" aria-live="polite">
          {visible.length === docs.length
            ? `${docs.length} documentos`
            : `${visible.length} de ${docs.length} documentos`}
        </p>
      </form>

      {docs.length === 0 && <p>Todavía no hay documentos publicados.</p>}
      {docs.length > 0 && visible.length === 0 && (
        <p>No hay documentos que coincidan con la búsqueda.</p>
      )}

      {SOURCES.map((s) => {
        const list = visible.filter((d) => d.source === s.id);
        if (list.length === 0) return null;
        return (
          <section key={s.id} aria-labelledby={`h-${s.id}`}>
            <h2 id={`h-${s.id}`}>{s.name}</h2>
            <div className="cards">
              {list.map((doc) => (
                <DocCard key={doc.id} doc={doc} />
              ))}
            </div>
          </section>
        );
      })}
    </>
  );
}
