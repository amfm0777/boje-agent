import Link from "next/link";
import DonateButton from "../components/DonateButton";
import "./globals.css";

export const metadata = {
  title: "BOE·BOJA Claro",
  description: "Boletines oficiales explicados en lenguaje claro.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="es">
      <body>
        <a className="skip" href="#contenido">
          Saltar al contenido
        </a>
        <header className="site-header">
          <Link href="/" className="brand">
            BOE·BOJA Claro
          </Link>
          <DonateButton />
        </header>
        <div id="contenido">{children}</div>
        <footer className="disclaimer" role="note">
          Resumen automático orientativo. No es asesoramiento jurídico. El texto válido es el
          publicado en el boletín oficial.
        </footer>
      </body>
    </html>
  );
}
