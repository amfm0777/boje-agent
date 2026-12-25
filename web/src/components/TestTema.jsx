"use client";

import { useState } from "react";

/** Test de opción única que se corrige en el navegador; no guarda nada. */
export default function TestTema({ preguntas }) {
  const [respuestas, setRespuestas] = useState({});
  const [corregido, setCorregido] = useState(false);
  const aciertos = preguntas.filter((p, i) => respuestas[i] === p.correcta).length;
  const contestadas = Object.keys(respuestas).length;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        setCorregido(true);
      }}
    >
      {preguntas.map((p, i) => (
        <fieldset key={i} className="pregunta" disabled={corregido}>
          <legend>
            {i + 1}. {p.pregunta}
          </legend>
          {p.opciones.map((opcion, j) => {
            const clase = !corregido
              ? ""
              : j === p.correcta
                ? " acierto"
                : respuestas[i] === j
                  ? " fallo"
                  : "";
            return (
              <label key={j} className={`opcion${clase}`}>
                <input
                  type="radio"
                  name={`p${i}`}
                  checked={respuestas[i] === j}
                  onChange={() => setRespuestas({ ...respuestas, [i]: j })}
                />
                <span>
                  {opcion}
                  {clase === " acierto" && <strong> ✓ Correcta</strong>}
                  {clase === " fallo" && <strong> ✗ Tu respuesta</strong>}
                </span>
              </label>
            );
          })}
          {corregido && (
            <p className="explicacion">
              {p.explicacion}{" "}
              {p.fuentes.map((f) => (
                <a key={f.url} className="chip" href={f.url} target="_blank" rel="noopener noreferrer">
                  {f.titulo} ↗
                </a>
              ))}
            </p>
          )}
        </fieldset>
      ))}
      <div aria-live="polite">
        {corregido && (
          <p className="lead">
            <strong>
              {aciertos} de {preguntas.length} correctas
            </strong>
          </p>
        )}
      </div>
      {corregido ? (
        <button
          type="button"
          className="boton"
          onClick={() => {
            setRespuestas({});
            setCorregido(false);
          }}
        >
          Repetir el test
        </button>
      ) : (
        <button type="submit" className="boton" disabled={contestadas === 0}>
          Corregir ({contestadas}/{preguntas.length} contestadas)
        </button>
      )}
    </form>
  );
}
