"""Gemeinsames Nachrichtenformat v1. Gegenstück in Node: node/nachricht.mjs"""
import hashlib
import json
import uuid
from datetime import datetime, timezone

PFLICHT = {
    "aufgabe": {"ablauf": str, "eingaben": dict, "abnahme": list, "abhaengig_von": list},
    "ergebnis": {"zusammenfassung": str, "belege": list},
    "fehler": {"ursache": str, "wiederholbar": bool, "versuch": int},
    "rueckfrage": {"frage": str, "blockiert": bool},
    "abhaengigkeit": {"braucht": str, "grund": str},
    "verbesserung": {"vorschlag": str, "nutzen": str, "status": str},
}
FELDER = {"v", "id", "typ", "von", "an", "auftrag", "zeit", "antwort_auf", "inhalt", "pruefsumme"}
MAX_INT = 2**53 - 1


class Ungueltig(ValueError):
    pass


def _nur_portabel(wert, pfad="inhalt"):
    """Nur Werte, die Python und JavaScript identisch serialisieren."""
    if wert is None or isinstance(wert, (bool, str)):
        return
    if isinstance(wert, int):
        if abs(wert) > MAX_INT:
            raise Ungueltig(f"{pfad}: Ganzzahl zu gross")
    elif isinstance(wert, list):
        for i, w in enumerate(wert):
            _nur_portabel(w, f"{pfad}[{i}]")
    elif isinstance(wert, dict):
        for k, w in wert.items():
            if not isinstance(k, str) or not k.isascii():
                raise Ungueltig(f"{pfad}: Schluessel muss ASCII sein")
            _nur_portabel(w, f"{pfad}.{k}")
    else:
        raise Ungueltig(f"{pfad}: {type(wert).__name__} nicht erlaubt (Kommazahlen als Text)")


def kanonisch(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def pruefsumme(msg):
    rest = {k: v for k, v in msg.items() if k != "pruefsumme"}
    return hashlib.sha256(kanonisch(rest).encode("utf-8")).hexdigest()


def pruefe(msg):
    if not isinstance(msg, dict) or set(msg) != FELDER:
        raise Ungueltig("Felder fehlen oder sind unbekannt")
    if msg["v"] != "1" or msg["typ"] not in PFLICHT:
        raise Ungueltig("Version oder Typ unbekannt")
    for f in ("id", "von", "an", "auftrag", "zeit"):
        if not isinstance(msg[f], str) or not msg[f].strip():
            raise Ungueltig(f"{f} fehlt")
    if msg["antwort_auf"] is not None and not isinstance(msg["antwort_auf"], str):
        raise Ungueltig("antwort_auf muss Text oder null sein")
    inhalt = msg["inhalt"]
    if not isinstance(inhalt, dict):
        raise Ungueltig("inhalt muss ein Objekt sein")
    for feld, art in PFLICHT[msg["typ"]].items():
        if type(inhalt.get(feld)) is not art:
            raise Ungueltig(f"inhalt.{feld} fehlt oder hat den falschen Typ")
    if msg["typ"] == "aufgabe" and not inhalt["abnahme"]:
        raise Ungueltig("Aufgabe ohne Abnahmekriterium")
    if msg["typ"] == "ergebnis" and not inhalt["belege"]:
        raise Ungueltig("Ergebnis ohne Beleg")
    if msg["typ"] == "verbesserung" and inhalt["status"] != "entwurf":
        raise Ungueltig("Verbesserungen starten immer als entwurf")
    _nur_portabel(inhalt)
    if pruefsumme(msg) != msg["pruefsumme"]:
        raise Ungueltig("Pruefsumme stimmt nicht")
    return msg


def neu(typ, von, an, auftrag, inhalt, antwort_auf=None):
    msg = {
        "v": "1", "id": str(uuid.uuid4()), "typ": typ, "von": von, "an": an,
        "auftrag": auftrag, "zeit": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "antwort_auf": antwort_auf, "inhalt": inhalt,
    }
    msg["pruefsumme"] = pruefsumme(msg)
    return pruefe(msg)
