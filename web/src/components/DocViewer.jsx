"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

const KIND_LABEL = { punto: "", plazo: "Plazo", cuantia: "Cuantía", vigor: "Entrada en vigor" };

// Imágenes de página: en el propio sitio (/data/pages) o en el bucket público de R2
// (NEXT_PUBLIC_PAGES_BASE_URL, p. ej. https://pub-xxxx.r2.dev/pages), fijado al compilar.
const PAGES_BASE = (process.env.NEXT_PUBLIC_PAGES_BASE_URL?.trim() || "/data/pages").replace(
  /\/+$/,
  "",
);

const FICHA_GROUPS = [
  ["plazo", "Plazos"],
  ["importe", "Importes"],
  ["vigor", "Entrada en vigor"],
  ["fecha", "Fechas mencionadas"],
  ["recurso", "Plazos para recurrir"],
];

/** Datos sacados con reglas del texto (sin IA); cada uno enlaza a su párrafo. */
function Ficha({ ficha, active, onSelect }) {
  return FICHA_GROUPS.map(([kind, label]) => {
    const items = ficha.filter((d) => d.kind === kind);
    if (items.length === 0) return null;
    return (
      <div key={kind} className="ficha-group">
        <h3>{label}</h3>
        <ul className="points">
          {items.map((d, i) => (
            <li key={`${d.anchor}-${i}`} className={`point${d.anchor === active ? " lit" : ""}`}>
              {kind !== "vigor" && <strong>{d.valor}: </strong>}
              <span className="muted">«{d.contexto}»</span>{" "}
              <button
                type="button"
                className="chip"
                aria-label={`Ver el párrafo ${shortAnchor(d.anchor)} en el documento`}
                onClick={() => onSelect(d.anchor)}
              >
                ¶ {shortAnchor(d.anchor)}
              </button>
            </li>
          ))}
        </ul>
      </div>
    );
  });
}

function shortAnchor(anchor) {
  return anchor.slice(anchor.indexOf("#") + 1);
}

/** Desplaza `container` para dejar `el` a `ratio` de su altura, sin mover la ventana. */
function scrollWithin(container, el, ratio) {
  const offset = el.getBoundingClientRect().top - container.getBoundingClientRect().top;
  container.scrollTo({
    top: container.scrollTop + offset - container.clientHeight * ratio,
    behavior: "smooth",
  });
}

/** Resumen + texto por párrafos a la izquierda; páginas con resaltado a la derecha. */
export default function DocViewer({ doc }) {
  const [selected, setSelected] = useState(null);
  const [hovered, setHovered] = useState(null);
  const [showUnverified, setShowUnverified] = useState(false);

  const boxesByPage = useMemo(() => {
    const map = new Map();
    for (const para of doc.paragraphs) {
      para.boxes.forEach((box, i) => {
        if (!map.has(box.page)) map.set(box.page, []);
        map.get(box.page).push({ anchor: para.anchor, bbox: box.bbox, first: i === 0 });
      });
    }
    return map;
  }, [doc]);

  const known = useMemo(() => new Set(doc.paragraphs.map((p) => p.anchor)), [doc]);

  // Ancla desde la URL: /doc/ID/#p3-12 (enlace profundo) y cambios posteriores del hash.
  useEffect(() => {
    const fromHash = () => {
      const hash = decodeURIComponent(window.location.hash.slice(1));
      const anchor = hash ? `${doc.id}#${hash}` : null;
      setSelected(anchor && known.has(anchor) ? anchor : null);
    };
    fromHash();
    window.addEventListener("hashchange", fromHash);
    return () => window.removeEventListener("hashchange", fromHash);
  }, [doc.id, known]);

  useEffect(() => {
    if (!selected) return;
    const box = document.getElementById(`box-${selected}`);
    const para = document.getElementById(`para-${selected}`);
    const pane = box?.closest(".pages");
    if (pane && pane.scrollHeight > pane.clientHeight) {
      // Escritorio: cada columna tiene su propio scroll; se mueven a la vez sin pisarse.
      scrollWithin(pane, box, 0.35);
      const panel = para?.closest(".panel");
      if (panel) scrollWithin(panel, para, 0.3);
    } else {
      // Móvil: una sola columna; se lleva la página del original a la vista.
      box?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [selected]);

  const select = useCallback((anchor) => {
    window.history.replaceState(null, "", `#${shortAnchor(anchor)}`);
    setSelected(anchor);
  }, []);

  const summary = doc.summary;
  const ficha = doc.ficha ?? [];
  const points = summary ? summary.points.filter((p) => showUnverified || p.verified) : [];
  const hidden = summary ? summary.points.filter((p) => !p.verified).length : 0;
  const active = hovered ?? selected;

  return (
    <div className="viewer">
      <section className="panel" aria-label="Resumen y texto">
        <header className="doc-head">
          <p className="card-meta">
            <span className={`badge badge-${doc.source.toLowerCase()}`}>{doc.source}</span>
            <span>{doc.id}</span>
          </p>
          <h1>{summary ? summary.resumen.titulo_llano : doc.title}</h1>
          {summary && <p className="lead">{summary.resumen.en_una_frase}</p>}
          {summary && <p className="muted">{doc.title}</p>}
          {doc.oposicion && (
            <p>
              <Link className="boton" href={`/oposiciones/${doc.id}/`}>
                Preparar esta oposición
              </Link>
            </p>
          )}
          {doc.url && (
            <p>
              <a href={doc.url} target="_blank" rel="noopener noreferrer">
                Ver el PDF en la fuente oficial
              </a>
            </p>
          )}
        </header>

        {summary ? (
          <section aria-labelledby="h-resumen">
            <h2 id="h-resumen">Lo importante</h2>
            {summary.resumen.a_quien_afecta.length > 0 && (
              <p>
                <strong>A quién afecta:</strong> {summary.resumen.a_quien_afecta.join("; ")}
              </p>
            )}
            <ul className="points">
              {points.map((point) => {
                const cites = point.citations.filter((c) => c.valid);
                const lit = cites.some((c) => c.anchor === active);
                return (
                  <li key={point.ord} className={`point${lit ? " lit" : ""}${point.verified ? "" : " unverified"}`}>
                    {KIND_LABEL[point.kind] && <strong>{KIND_LABEL[point.kind]}: </strong>}
                    {point.text}
                    {!point.verified && <span className="warn"> (sin cita verificada)</span>}{" "}
                    {cites.map((c) => (
                      <button
                        key={c.anchor}
                        type="button"
                        className="chip"
                        title={`«${c.quote}»`}
                        aria-label={`Ver el párrafo ${shortAnchor(c.anchor)} en el documento`}
                        onClick={() => select(c.anchor)}
                      >
                        ¶ {shortAnchor(c.anchor)}
                      </button>
                    ))}
                  </li>
                );
              })}
            </ul>
            {hidden > 0 && (
              <label className="toggle">
                <input
                  type="checkbox"
                  checked={showUnverified}
                  onChange={(e) => setShowUnverified(e.target.checked)}
                />{" "}
                Mostrar {hidden} {hidden === 1 ? "punto" : "puntos"} sin cita verificada
              </label>
            )}
          </section>
        ) : (
          <p className="notice">
            Este documento aún no tiene resumen en lenguaje claro. Pulsa cualquier párrafo para
            verlo resaltado en el original.
          </p>
        )}

        {ficha.length > 0 &&
          (summary ? (
            <details className="ficha">
              <summary>Datos detectados en el texto ({ficha.length})</summary>
              <p className="muted">Sacados automáticamente del texto, sin IA. Compruébalos en el original.</p>
              <Ficha ficha={ficha} active={active} onSelect={select} />
            </details>
          ) : (
            <section className="ficha" aria-labelledby="h-ficha">
              <h2 id="h-ficha">Datos clave</h2>
              <p className="muted">Sacados automáticamente del texto, sin IA. Compruébalos en el original.</p>
              <Ficha ficha={ficha} active={active} onSelect={select} />
            </section>
          ))}

        <section aria-labelledby="h-texto">
          <h2 id="h-texto">Texto del documento</h2>
          <ol className="paras">
            {doc.paragraphs.map((para) => {
              const isActive = para.anchor === active;
              return (
                <li key={para.anchor} id={`para-${para.anchor}`}>
                  <button
                    type="button"
                    className={`para${isActive ? " lit" : ""}${para.kind === "tabla" ? " table" : ""}`}
                    aria-pressed={para.anchor === selected}
                    onClick={() => select(para.anchor)}
                    onMouseEnter={() => setHovered(para.anchor)}
                    onMouseLeave={() => setHovered(null)}
                  >
                    <span className="anchor">¶ {shortAnchor(para.anchor)}</span>
                    {para.heading_path.length > 0 && (
                      <span className="path">{para.heading_path.join(" › ")}</span>
                    )}
                    <span className="para-text">{para.text}</span>
                  </button>
                </li>
              );
            })}
          </ol>
        </section>
      </section>

      <section className="pages" aria-label="Documento original">
        {doc.page_sizes.map((page) => (
          <figure key={page.n} className="page" style={{ aspectRatio: `${page.width} / ${page.height}` }}>
            <img
              src={`${PAGES_BASE}/${doc.id}/${page.n}.jpg`}
              alt={`Página ${page.n} del documento original`}
              loading={page.n <= 2 ? "eager" : "lazy"}
            />
            {(boxesByPage.get(page.n) ?? []).map((box, i) => {
              const [x0, y0, x1, y1] = box.bbox;
              const isActive = box.anchor === active;
              return (
                <span
                  key={`${box.anchor}-${i}`}
                  id={box.first ? `box-${box.anchor}` : undefined}
                  className={`hl${isActive ? " lit" : ""}`}
                  style={{
                    left: `${(x0 / page.width) * 100}%`,
                    top: `${(y0 / page.height) * 100}%`,
                    width: `${((x1 - x0) / page.width) * 100}%`,
                    height: `${((y1 - y0) / page.height) * 100}%`,
                  }}
                  onMouseEnter={() => setHovered(box.anchor)}
                  onMouseLeave={() => setHovered(null)}
                  onClick={() => select(box.anchor)}
                  aria-hidden="true"
                />
              );
            })}
            <figcaption>Página {page.n}</figcaption>
          </figure>
        ))}
      </section>
    </div>
  );
}
