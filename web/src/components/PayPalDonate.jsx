"use client";

// Botón de donación alojado en PayPal (Hosted Buttons). El client-id es público por diseño;
// el ID del botón se fija en la compilación con NEXT_PUBLIC_PAYPAL_HOSTED_BUTTON_ID.
// Sin ese ID, el bloque no se muestra.
import { useEffect, useId, useState } from "react";

const CLIENT_ID =
  process.env.NEXT_PUBLIC_PAYPAL_CLIENT_ID ||
  "BAAUBx6hJhNxR9IW-sYWvakOpThwmNqbbKpca3SKPFfw1QqB3G3Bc6gzZTHJbltiu31qwgjgl6Y5P5jBUI";
const BUTTON_ID = process.env.NEXT_PUBLIC_PAYPAL_HOSTED_BUTTON_ID?.trim();
const SDK_URL =
  `https://www.paypal.com/sdk/js?client-id=${encodeURIComponent(CLIENT_ID)}` +
  "&components=hosted-buttons&disable-funding=venmo&currency=EUR";

let sdkPromise = null;

function loadSdk() {
  if (window.paypal?.HostedButtons) return Promise.resolve(window.paypal);
  if (!sdkPromise) {
    sdkPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = SDK_URL;
      script.async = true;
      script.onload = () => resolve(window.paypal);
      script.onerror = () => {
        sdkPromise = null;
        reject(new Error("No se pudo cargar PayPal"));
      };
      document.head.appendChild(script);
    });
  }
  return sdkPromise;
}

export default function PayPalDonate() {
  const containerId = `paypal-container-${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const [error, setError] = useState(false);

  useEffect(() => {
    if (!BUTTON_ID) return undefined;
    let cancelled = false;
    loadSdk()
      .then((paypal) => {
        const container = document.getElementById(containerId);
        if (cancelled || !container || container.childElementCount > 0) return;
        return paypal.HostedButtons({ hostedButtonId: BUTTON_ID }).render(`#${containerId}`);
      })
      .catch(() => !cancelled && setError(true));
    return () => {
      cancelled = true;
    };
  }, [containerId]);

  if (!BUTTON_ID) return null;
  return (
    <section className="donate-block" aria-labelledby="h-donar">
      <h2 id="h-donar">Apoya el proyecto</h2>
      <p>
        BOE·BOJA Claro es gratuito y sin publicidad. Si te resulta útil, puedes ayudar a cubrir
        los costes con una donación.
      </p>
      {error ? (
        <p className="muted">No se pudo cargar el botón de PayPal. Inténtalo más tarde.</p>
      ) : (
        <div id={containerId} className="paypal-container" />
      )}
    </section>
  );
}
