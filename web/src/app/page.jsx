import DocBrowser from "../components/DocBrowser";
import PayPalDonate from "../components/PayPalDonate";
import { getIndex } from "../lib/data";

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
      </section>

      <DocBrowser docs={docs} />

      <PayPalDonate />
    </main>
  );
}
