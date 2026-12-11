import "./globals.css";

export const metadata = {
  title: "BOE·BOJA Claro",
  description: "Boletines oficiales explicados en lenguaje claro.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="es">
      <body>{children}</body>
    </html>
  );
}
