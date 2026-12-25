import { readFileSync, existsSync } from "node:fs";
import path from "node:path";

// Datos generados por `boeclaro export-web` en public/data (se leen al compilar).
const DATA_DIR = path.join(process.cwd(), "public", "data");

function readJson(file, fallback) {
  const full = path.join(DATA_DIR, file);
  if (!existsSync(full)) return fallback;
  return JSON.parse(readFileSync(full, "utf-8"));
}

export function getIndex() {
  return readJson("index.json", []);
}

export function getDocument(id) {
  return readJson(path.join("docs", `${id}.json`), null);
}

export function getOposicion(id) {
  return readJson(path.join("oposiciones", `${id}.json`), null);
}

export function getMaterial(clave) {
  return readJson(path.join("material", `${clave}.json`), null);
}
