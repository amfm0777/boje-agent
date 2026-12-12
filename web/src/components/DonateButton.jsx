// Botón de donación con PayPal. El enlace se fija en la compilación con
// NEXT_PUBLIC_PAYPAL_DONATE_URL (p. ej. https://www.paypal.com/donate/?hosted_button_id=XXXX
// o https://paypal.me/usuario). Si no está definido o no es de PayPal, no se muestra.
const ALLOWED = /^https:\/\/(www\.)?(paypal\.com|paypal\.me)\//;

export default function DonateButton() {
  const url = process.env.NEXT_PUBLIC_PAYPAL_DONATE_URL?.trim();
  if (!url || !ALLOWED.test(url)) return null;
  return (
    <a className="donate" href={url} target="_blank" rel="noopener noreferrer">
      Donar con PayPal
      <span className="visually-hidden"> (se abre en una ventana nueva)</span>
    </a>
  );
}
