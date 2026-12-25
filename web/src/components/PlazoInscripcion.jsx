"use client";

import { useEffect, useState } from "react";

/** Fecha de hoy en España, AAAA-MM-DD. */
function hoyEnEspana() {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Madrid" }).format(new Date());
}

/**
 * Botón de inscripción. La web es estática: si el plazo ha vencido se decide en el navegador.
 * `compacto` muestra solo el aviso de plazo cerrado (tarjetas de la portada).
 */
export default function PlazoInscripcion({ url, fin, estimado, compacto = false }) {
  const [vencido, setVencido] = useState(false);
  useEffect(() => {
    setVencido(Boolean(fin) && hoyEnEspana() > fin);
  }, [fin]);

  if (vencido) {
    return (
      <span className="badge badge-cerrado">
        {estimado ? "Plazo probablemente cerrado" : "Plazo cerrado"}
      </span>
    );
  }
  if (compacto || !url) return null;
  return (
    <a className="boton" href={url} target="_blank" rel="noopener noreferrer">
      Inscribirse en la web oficial ↗
    </a>
  );
}
