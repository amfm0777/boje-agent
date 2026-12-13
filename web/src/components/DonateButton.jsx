// Botón de donación con PayPal, arriba a la derecha en todas las páginas. El enlace se fija
// en la compilación con NEXT_PUBLIC_PAYPAL_DONATE_URL (p. ej. https://paypal.me/usuario) o,
// si no está, con la página de pago del botón alojado (NEXT_PUBLIC_PAYPAL_HOSTED_BUTTON_ID,
// el mismo que usa el bloque de la portada). Si el enlace no es de PayPal, no se muestra.
const ALLOWED = /^https:\/\/(www\.)?(paypal\.com|paypal\.me)\//;

function donateUrl() {
  const direct = process.env.NEXT_PUBLIC_PAYPAL_DONATE_URL?.trim();
  if (direct) return direct;
  const id = process.env.NEXT_PUBLIC_PAYPAL_HOSTED_BUTTON_ID?.trim();
  return id ? `https://www.paypal.com/ncp/payment/${encodeURIComponent(id)}` : null;
}

export default function DonateButton() {
  const url = donateUrl();
  if (!url || !ALLOWED.test(url)) return null;
  return (
    <a className="donate" href={url} target="_blank" rel="noopener noreferrer">
      <svg className="donate-icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
        <path
          fill="currentColor"
          d="M12 21s-7.5-4.6-9.6-9.1C.9 8.6 3 5 6.6 5c2.1 0 3.6 1.1 4.4 2.5h2C13.8 6.1 15.3 5 17.4 5 21 5 23.1 8.6 21.6 11.9 19.5 16.4 12 21 12 21z"
        />
      </svg>
      <span>Donar con PayPal</span>
      <span className="visually-hidden"> (se abre en una ventana nueva)</span>
    </a>
  );
}
