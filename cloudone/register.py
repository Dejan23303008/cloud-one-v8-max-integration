"""Auftragszustand in SQLite: Doppelstartschutz, Wiederaufnahme, Gegenpruefung.

Kein Ersatz fuer ein bestehendes Projektregister: export()/senden() tauschen
Nachrichten als JSON-Zeilen mit anderen Systemen aus.
"""
import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .nachricht import kanonisch, neu, pruefe

SCHEMA = """
CREATE TABLE IF NOT EXISTS nachricht(
  nr INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, an TEXT NOT NULL,
  json TEXT NOT NULL, quittiert REAL);
CREATE TABLE IF NOT EXISTS auftrag(
  auftrag TEXT PRIMARY KEY, nachricht TEXT NOT NULL, inhalt TEXT NOT NULL,
  von TEXT NOT NULL, an TEXT NOT NULL, zustand TEXT NOT NULL DEFAULT 'offen',
  marke TEXT, frist REAL, versuche INTEGER NOT NULL DEFAULT 0,
  stand TEXT NOT NULL DEFAULT '{}', bearbeiter TEXT, belege TEXT, hinweis TEXT);
"""


class Konflikt(RuntimeError):
    pass


def datei_hash(pfad):
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        while block := f.read(2**20):
            h.update(block)
    return h.hexdigest()


class Register:
    def __init__(self, pfad, max_versuche=3, uhr=time.time):
        self.db = sqlite3.connect(pfad, timeout=10, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.max_versuche, self.uhr = max_versuche, uhr

    @contextmanager
    def _tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    # --- Nachrichten ---
    def _ablegen(self, msg):
        text = kanonisch(msg)
        alt = self.db.execute("SELECT json FROM nachricht WHERE id=?", (msg["id"],)).fetchone()
        if alt:
            if alt["json"] != text:
                raise Konflikt("gleiche Nachrichten-ID, anderer Inhalt")
            return "doppelt"
        if msg["typ"] == "aufgabe":
            inhalt = kanonisch(msg["inhalt"])
            a = self.db.execute("SELECT * FROM auftrag WHERE auftrag=?", (msg["auftrag"],)).fetchone()
            if a:
                if (a["inhalt"], a["an"]) != (inhalt, msg["an"]):
                    raise Konflikt("Auftragsnummer mit anderem Inhalt schon vergeben")
                return "doppelt"
            self.db.execute(
                "INSERT INTO auftrag(auftrag,nachricht,inhalt,von,an) VALUES(?,?,?,?,?)",
                (msg["auftrag"], msg["id"], inhalt, msg["von"], msg["an"]))
        self.db.execute("INSERT INTO nachricht(id,an,json) VALUES(?,?,?)", (msg["id"], msg["an"], text))
        return "neu"

    def senden(self, msg):
        pruefe(msg)
        with self._tx():
            return self._ablegen(msg)

    def posteingang(self, an):
        return [json.loads(z["json"]) for z in self.db.execute(
            "SELECT json FROM nachricht WHERE an=? AND quittiert IS NULL ORDER BY nr", (an,))]

    def quittieren(self, nachricht_id, wer):
        n = self.db.execute("UPDATE nachricht SET quittiert=? WHERE id=? AND an=? AND quittiert IS NULL",
                            (self.uhr(), nachricht_id, wer)).rowcount
        if not n:
            raise Konflikt("nicht an diesen Empfaenger gerichtet oder schon quittiert")

    def export(self):
        return [z["json"] for z in self.db.execute("SELECT json FROM nachricht ORDER BY nr")]

    # --- Auftraege ---
    def auftrag(self, nr):
        z = self.db.execute("SELECT * FROM auftrag WHERE auftrag=?", (nr,)).fetchone()
        if not z:
            raise Konflikt(f"Auftrag {nr} unbekannt")
        d = dict(z)
        for f in ("inhalt", "stand", "belege"):
            d[f] = json.loads(d[f]) if d[f] else None
        return d

    def uebernehmen(self, nr, wer, sekunden=600):
        """Genau ein Bearbeiter gewinnt. Nach Fristablauf darf neu uebernommen werden."""
        with self._tx():
            a = self.auftrag(nr)
            if a["an"] != wer:
                raise Konflikt("Auftrag ist an jemand anderen gerichtet")
            abgelaufen = a["zustand"] == "laeuft" and a["frist"] < self.uhr()
            if a["zustand"] != "offen" and not abgelaufen:
                raise Konflikt(f"kein Start: Zustand {a['zustand']}")
            for dep in a["inhalt"]["abhaengig_von"]:
                z = self.db.execute("SELECT zustand FROM auftrag WHERE auftrag=?", (dep,)).fetchone()
                if not z or z["zustand"] != "fertig":
                    raise Konflikt(f"wartet auf {dep}")
            gesperrt = a["versuche"] >= self.max_versuche
            if gesperrt:
                self.db.execute("UPDATE auftrag SET zustand='gesperrt',marke=NULL WHERE auftrag=?", (nr,))
            else:
                marke = uuid.uuid4().hex
                self.db.execute(
                    "UPDATE auftrag SET zustand='laeuft',marke=?,frist=?,versuche=versuche+1,bearbeiter=? "
                    "WHERE auftrag=?", (marke, self.uhr() + sekunden, wer, nr))
        if gesperrt:
            raise Konflikt("gesperrt: Versuche aufgebraucht")
        return marke, a["stand"]

    def _mit_marke(self, nr, marke):
        a = self.auftrag(nr)
        if a["zustand"] != "laeuft" or a["marke"] != marke:
            raise Konflikt("Marke ungueltig: Auftrag wurde anderweitig uebernommen")
        return a

    def _melden(self, a, typ, inhalt, von):
        self._ablegen(neu(typ, von, a["von"], a["auftrag"], inhalt, a["nachricht"]))

    def zwischenstand(self, nr, marke, stand, sekunden=600):
        with self._tx():
            self._mit_marke(nr, marke)
            self.db.execute("UPDATE auftrag SET stand=?,frist=? WHERE auftrag=?",
                            (kanonisch(stand), self.uhr() + sekunden, nr))

    def abgeben(self, nr, marke, belege):
        """belege: Liste von {"datei":..., "sha256":...}. Fertig wird es erst durch pruefen()."""
        if not belege:
            raise Konflikt("kein Beleg, keine Abgabe")
        with self._tx():
            self._mit_marke(nr, marke)
            self.db.execute("UPDATE auftrag SET zustand='zur_pruefung',marke=NULL,belege=? WHERE auftrag=?",
                            (kanonisch(belege), nr))

    def fehlschlag(self, nr, marke, ursache, wiederholbar=True):
        with self._tx():
            a = self._mit_marke(nr, marke)
            weiter = wiederholbar and a["versuche"] < self.max_versuche
            self.db.execute("UPDATE auftrag SET zustand=?,marke=NULL,hinweis=? WHERE auftrag=?",
                            ("offen" if weiter else "gesperrt", ursache, nr))
            self._melden(a, "fehler", {"ursache": ursache, "wiederholbar": weiter,
                                       "versuch": a["versuche"]}, a["bearbeiter"])

    def pruefen(self, nr, pruefer, kontrolle):
        """Vier-Augen-Prinzip. kontrolle(auftrag) liefert eine Liste von Maengeln."""
        a = self.auftrag(nr)
        if a["zustand"] != "zur_pruefung":
            raise Konflikt("nichts zu pruefen")
        if pruefer == a["bearbeiter"]:
            raise Konflikt("Bearbeiter darf nicht selbst abnehmen")
        maengel = [f"Beleg fehlt oder veraendert: {b['datei']}" for b in a["belege"]
                   if not Path(b["datei"]).is_file() or datei_hash(b["datei"]) != b["sha256"]]
        maengel = maengel or list(kontrolle(a))
        with self._tx():
            jetzt = self.auftrag(nr)
            if (jetzt["zustand"], jetzt["belege"]) != ("zur_pruefung", a["belege"]):
                raise Konflikt("Auftrag hat sich waehrend der Pruefung geaendert")
            if maengel:
                offen = a["versuche"] < self.max_versuche
                self.db.execute("UPDATE auftrag SET zustand=?,stand='{}',hinweis=? WHERE auftrag=?",
                                ("offen" if offen else "gesperrt", "; ".join(maengel), nr))
                self._melden(a, "fehler", {"ursache": "; ".join(maengel), "wiederholbar": offen,
                                           "versuch": a["versuche"]}, pruefer)
            else:
                self.db.execute("UPDATE auftrag SET zustand='fertig',hinweis=NULL WHERE auftrag=?", (nr,))
                self._melden(a, "ergebnis", {"zusammenfassung": f"geprueft von {pruefer}",
                                             "belege": a["belege"]}, pruefer)
        return maengel
