// Nachrichtenformat v1 in Node. Erzeugt und prueft dieselbe Pruefsumme wie cloudone/nachricht.py.
// Die vollstaendige Feldpruefung macht der Empfaenger (Python-Register).
import { createHash, randomUUID } from "node:crypto";
import { pathToFileURL } from "node:url";

export function kanonisch(w) {
  if (typeof w === "number" && !Number.isSafeInteger(w)) throw new Error("Kommazahlen als Text senden");
  if (Array.isArray(w)) return "[" + w.map(kanonisch).join(",") + "]";
  if (w && typeof w === "object")
    return "{" + Object.keys(w).sort().map((k) => JSON.stringify(k) + ":" + kanonisch(w[k])).join(",") + "}";
  if (w === undefined) throw new Error("undefined ist nicht erlaubt");
  return JSON.stringify(w);
}
export function pruefsumme(msg) {
  const { pruefsumme: _, ...rest } = msg;
  return createHash("sha256").update(kanonisch(rest), "utf8").digest("hex");
}
export function neu(typ, von, an, auftrag, inhalt, antwort_auf = null) {
  const m = { v: "1", id: randomUUID(), typ, von, an, auftrag,
    zeit: new Date().toISOString().slice(0, 19) + "Z", antwort_auf, inhalt };
  return { ...m, pruefsumme: pruefsumme(m) };
}
// Aufruf: node nachricht.mjs neu typ von an auftrag '{"..."}'   |   node nachricht.mjs pruefe < datei.jsonl
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [, , was, typ, von, an, auftrag, inhalt] = process.argv;
  if (was === "neu") console.log(JSON.stringify(neu(typ, von, an, auftrag, JSON.parse(inhalt))));
  else {
    const { readFileSync } = await import("node:fs");
    for (const z of readFileSync(0, "utf8").split("\n").filter((x) => x.trim())) {
      const m = JSON.parse(z);
      if (pruefsumme(m) !== m.pruefsumme) { console.error("Pruefsumme falsch: " + m.id); process.exit(1); }
    }
    console.log("ok");
  }
}
