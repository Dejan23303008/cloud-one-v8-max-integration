# cloud-one-v8-max-integration

## CLOUD ONE: Aufgabenaustausch zwischen KIs (Entwurf v1)

Kleiner Baustein ohne Zusatzpakete: Python ab 3.9, optional Node und FFmpeg.
Er ersetzt kein bestehendes Projektregister, sondern tauscht Nachrichten als JSON-Zeilen aus.
Es läuft nichts dauerhaft im Hintergrund, jeder Befehl endet sofort nach getaner Arbeit.

## Nachricht

| Feld | Inhalt |
|---|---|
| `v` | immer `"1"` |
| `id` | eindeutig; dieselbe Nachricht zweimal zu senden ist unschädlich |
| `typ` | siehe unten |
| `von`, `an` | Name des Systems |
| `auftrag` | Auftragsnummer, unter der alles zusammenläuft |
| `zeit` | UTC |
| `antwort_auf` | `id` oder `null` |
| `inhalt` | Pflichtfelder je Typ |
| `pruefsumme` | SHA-256 über alle anderen Felder, Schlüssel sortiert, ohne Leerzeichen |

| Typ | Pflichtfelder in `inhalt` |
|---|---|
| `aufgabe` | `ablauf`, `eingaben`, `abnahme` (mindestens ein Kriterium), `abhaengig_von` |
| `ergebnis` | `zusammenfassung`, `belege` (mindestens einer) |
| `fehler` | `ursache`, `wiederholbar`, `versuch` |
| `rueckfrage` | `frage`, `blockiert` |
| `abhaengigkeit` | `braucht`, `grund` |
| `verbesserung` | `vorschlag`, `nutzen`, `status` (immer `entwurf`) |

Kommazahlen als Text senden, weil Python und JavaScript sie unterschiedlich schreiben.

## Zustände

`offen` → `laeuft` → `zur_pruefung` → `fertig`. Bei Mängeln zurück zu `offen`, nach drei Versuchen `gesperrt`.
Bearbeiter und Prüfer müssen verschiedene Namen haben.

## Benutzung

    node node/nachricht.mjs neu aufgabe chef bau A1 \
      '{"ablauf":"testclip_9x16","eingaben":{"sekunden":2},"abnahme":["1080x1920 mit Ton"],"abhaengig_von":[]}' \
      | python3 -m cloudone senden
    python3 -m cloudone arbeiten A1 bau ausgabe
    python3 -m cloudone pruefen A1 pruefer
    python3 -m cloudone posteingang chef
    python3 -m cloudone quittieren <id> chef

Tests: `python3 -m unittest tests.test_bus tests.test_medien`

Videos prüfen: siehe [ERFAHRUNGEN.md](ERFAHRUNGEN.md)

Neuer Ablauf: Funktion in `SCHRITTE` (`cloudone/ablaeufe.py`) eintragen, testen, dann in `GEPRUEFT` aufnehmen.
`kombinieren()` schlägt nur Ketten vor und gibt nie etwas frei.

## Grenzen

- Namen werden nicht authentifiziert. Die Prüfsumme erkennt Fehler, keine Fälscher.
- Die SQLite-Datei gehört auf genau einen Rechner, nicht in einen Sync-Ordner. Zwischen Mac und Cloud nur Nachrichten austauschen.
- Belege sind lokale Dateipfade. Der Prüfer braucht Zugriff auf dieselbe Datei.
- Die macOS-Speichermessung ist nur gegen eine Beispielausgabe getestet.
