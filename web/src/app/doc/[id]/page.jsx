import Link from "next/link";
import { notFound } from "next/navigation";
import DocViewer from "../../../components/DocViewer";
import { getDocument, getIndex } from "../../../lib/data";

export const dynamicParams = false;

export function generateStaticParams() {
  const ids = getIndex().map((doc) => ({ id: doc.id }));
  // La exportación estática exige al menos una ruta.
  return ids.length > 0 ? ids : [{ id: "sin-documentos" }];
}

export async function generateMetadata({ params }) {
  const { id } = await params;
  const doc = getDocument(id);
  if (!doc) return { title: "Documento no encontrado · BOE·BOJA Claro" };
  const title = doc.summary ? doc.summary.resumen.titulo_llano : doc.title;
  return { title: `${title.slice(0, 80)} · BOE·BOJA Claro`, description: doc.title };
}

export default async function DocPage({ params }) {
  const { id } = await params;
  const doc = getDocument(id);
  if (!doc) notFound();
  return (
    <main className="doc">
      <nav className="crumbs" aria-label="Migas de pan">
        <Link href="/">← Inicio</Link>
      </nav>
      <DocViewer doc={doc} />
    </main>
  );
}
