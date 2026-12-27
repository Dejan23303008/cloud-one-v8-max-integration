import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cloudone import ablaeufe, ressourcen
from cloudone.nachricht import Ungueltig, neu, pruefe
from cloudone.register import Konflikt, Register, datei_hash

WURZEL = Path(__file__).parent.parent
NODE = ["node", str(WURZEL / "node/nachricht.mjs")]


def aufgabe(nr="A1", dep=(), ablauf="testclip_9x16", sekunden=1):
    return neu("aufgabe", "chef", "bau", nr, {
        "ablauf": ablauf, "eingaben": {"sekunden": sekunden},
        "abnahme": ["1080x1920 mit Ton"], "abhaengig_von": list(dep)})


class Basis(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.o = Path(t.name)
        self.zeit = 1000.0
        self.r = self.reg()

    def reg(self):
        r = Register(self.o / "r.sqlite", uhr=lambda: self.zeit)
        self.addCleanup(r.db.close)
        return r

    def beleg(self, text="x"):
        p = self.o / "beleg"
        p.write_text(text)
        return [{"datei": str(p), "sha256": datei_hash(p)}]


class Format(Basis):
    def test_manipulation_und_luecken(self):
        m = aufgabe()
        m["inhalt"]["eingaben"]["sekunden"] = 9
        with self.assertRaises(Ungueltig):
            pruefe(m)
        for typ, inhalt in [("ergebnis", {"zusammenfassung": "fertig", "belege": []}),
                            ("verbesserung", {"vorschlag": "a", "nutzen": "b", "status": "aktiv"}),
                            ("fehler", {"ursache": "a", "wiederholbar": True, "versuch": True}),
                            ("rueckfrage", {"frage": "a", "blockiert": False, "x": 1.5})]:
            with self.subTest(typ), self.assertRaises(Ungueltig):
                neu(typ, "a", "b", "A1", inhalt)

    def test_node_und_python_verstehen_sich(self):
        inhalt = {"frage": "Größe? \u2028 \"\\ \n\x7f 😀", "blockiert": True, "b": [1, None], "B": {"z": 0, "a": -3}}
        aus = subprocess.run(NODE + ["neu", "rueckfrage", "node", "python", "A1", json.dumps(inhalt)],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(self.r.senden(json.loads(aus)), "neu")
        self.r.senden(neu("rueckfrage", "python", "node", "A1", inhalt))
        zeilen = "\n".join(self.r.export())
        self.assertEqual(subprocess.run(NODE + ["pruefe"], input=zeilen, capture_output=True,
                                        text=True).stdout.strip(), "ok")
        kaputt = zeilen.replace("blockiert\":true", "blockiert\":false")
        self.assertEqual(subprocess.run(NODE + ["pruefe"], input=kaputt, capture_output=True,
                                        text=True).returncode, 1)


class Ablauf(Basis):
    def test_doppelte_zustellung(self):
        m = aufgabe()
        self.assertEqual([self.r.senden(m), self.r.senden(m), self.r.senden(aufgabe())],
                         ["neu", "doppelt", "doppelt"])
        with self.assertRaises(Konflikt):
            self.r.senden(aufgabe(sekunden=2))

    def test_nur_einer_startet(self):
        self.r.senden(aufgabe())

        def versuch(_):
            r = Register(self.o / "r.sqlite", uhr=lambda: 1000.0)
            try:
                return bool(r.uebernehmen("A1", "bau"))
            except Konflikt:
                return False
            finally:
                r.db.close()
        with ThreadPoolExecutor(16) as p:
            self.assertEqual(sum(p.map(versuch, range(40))), 1)

    def test_verdraengter_bearbeiter_kann_nichts_mehr_abgeben(self):
        self.r.senden(aufgabe())
        alt, _ = self.r.uebernehmen("A1", "bau", 10)
        self.r.zwischenstand("A1", alt, {"s": 1}, 10)
        self.zeit += 11
        _, stand = self.r.uebernehmen("A1", "bau", 10)
        self.assertEqual(stand, {"s": 1})
        with self.assertRaises(Konflikt):
            self.r.abgeben("A1", alt, self.beleg())

    def test_abhaengigkeit_und_empfaenger(self):
        self.r.senden(aufgabe("A1"))
        self.r.senden(aufgabe("A2", ["A1"]))
        with self.assertRaisesRegex(Konflikt, "wartet auf A1"):
            self.r.uebernehmen("A2", "bau")
        with self.assertRaises(Konflikt):
            self.r.uebernehmen("A1", "fremd")

    def test_wiederholungen_sind_begrenzt(self):
        self.r.senden(aufgabe())
        for _ in range(3):
            self.r.fehlschlag("A1", self.r.uebernehmen("A1", "bau")[0], "kaputt")
        self.assertEqual(self.r.auftrag("A1")["zustand"], "gesperrt")
        self.assertEqual([m["inhalt"]["wiederholbar"] for m in self.r.posteingang("chef")], [True, True, False])

    def test_abstuerze_sperren_ebenfalls(self):
        self.r.senden(aufgabe())
        for _ in range(3):
            self.r.uebernehmen("A1", "bau", 10)
            self.zeit += 11
        with self.assertRaisesRegex(Konflikt, "gesperrt"):
            self.r.uebernehmen("A1", "bau")
        self.assertEqual(self.reg().auftrag("A1")["zustand"], "gesperrt")

    def test_gegenpruefung(self):
        self.r.senden(aufgabe())
        self.r.abgeben("A1", self.r.uebernehmen("A1", "bau")[0], self.beleg())
        with self.assertRaisesRegex(Konflikt, "selbst"):
            self.r.pruefen("A1", "bau", lambda a: [])
        (self.o / "beleg").write_text("veraendert")
        self.assertTrue(self.r.pruefen("A1", "pruef", lambda a: []))
        self.assertEqual(self.r.auftrag("A1")["zustand"], "offen")

    def test_quittung_nur_vom_empfaenger(self):
        m = aufgabe()
        self.r.senden(m)
        with self.assertRaises(Konflikt):
            self.r.quittieren(m["id"], "chef")
        self.r.quittieren(m["id"], "bau")
        self.assertEqual(self.r.posteingang("bau"), [])


class Media(Basis):
    def test_echter_ffmpeg_lauf_bis_zur_abnahme(self):
        self.r.senden(aufgabe())
        self.assertEqual(ablaeufe.ausfuehren(self.r, "A1", "bau", self.o / "m"), ["testbild", "hochformat"])
        self.assertEqual(self.r.pruefen("A1", "pruef", ablaeufe.kontrolle_9x16), [])
        self.assertEqual(self.r.auftrag("A1")["zustand"], "fertig")
        self.assertEqual(self.r.posteingang("chef")[0]["typ"], "ergebnis")
        with self.assertRaises(Konflikt):
            ablaeufe.ausfuehren(self.r, "A1", "bau", self.o / "m")

    def test_schlechtes_video_faellt_durch(self):
        self.r.senden(aufgabe())
        p = self.o / "quer.mp4"
        ablaeufe.testbild(None, p, {"sekunden": 2})
        marke, _ = self.r.uebernehmen("A1", "bau")
        self.r.abgeben("A1", marke, [{"datei": str(p), "sha256": datei_hash(p)}])
        self.assertEqual(self.r.pruefen("A1", "pruef", ablaeufe.kontrolle_9x16),
                         ["nicht 1080x1920", "Dauer weicht ab"])

    def test_wiederaufnahme_nach_hartem_abbruch(self):
        """Prozess wird im zweiten Schritt mit SIGKILL beendet."""
        self.r.senden(aufgabe())
        code = ("import sys,time;from cloudone import ablaeufe as a;from cloudone.register import Register\n"
                "e,z,_=a.SCHRITTE['hochformat'];a.SCHRITTE['hochformat']=(e,z,lambda *x:time.sleep(60))\n"
                "a.ausfuehren(Register(sys.argv[1],uhr=lambda:1000.0),'A1','bau',sys.argv[2])")
        k = subprocess.Popen([sys.executable, "-c", code, str(self.o / "r.sqlite"), str(self.o / "m")], cwd=WURZEL)
        ende = time.time() + 30
        while not self.r.auftrag("A1")["stand"]:
            self.assertLess(time.time(), ende)
            time.sleep(0.05)
        os.kill(k.pid, signal.SIGKILL)
        k.wait()
        with self.assertRaises(Konflikt):
            ablaeufe.ausfuehren(self.r, "A1", "bau", self.o / "m")
        self.zeit += 601
        self.assertEqual(ablaeufe.ausfuehren(self.r, "A1", "bau", self.o / "m"), ["hochformat"])

    def test_ffmpeg_fehler_wird_gemeldet(self):
        self.r.senden(aufgabe(sekunden=-1))
        with self.assertRaises(subprocess.CalledProcessError):
            ablaeufe.ausfuehren(self.r, "A1", "bau", self.o / "m")
        self.assertEqual(self.r.posteingang("chef")[0]["typ"], "fehler")

    def test_entwurf_und_engpass_starten_nicht(self):
        e = ablaeufe.kombinieren("nichts", "video_9x16")
        self.assertEqual(e, {"schritte": ["testbild", "hochformat"], "status": "entwurf"})
        self.assertIsNone(ablaeufe.kombinieren("nichts", "hologramm"))
        self.r.senden(aufgabe("A1", ablauf="entwurf_x"))
        with self.assertRaises(PermissionError):
            ablaeufe.ausfuehren(self.r, "A1", "bau", self.o)
        self.r.senden(aufgabe("A2"))
        with self.assertRaises(ResourceWarning):
            ablaeufe.ausfuehren(self.r, "A2", "bau", self.o, {"ram_mb": 100, "platte_mb": 9999})
        self.assertEqual(self.r.auftrag("A2")["versuche"], 0)


class Ressourcen(unittest.TestCase):
    def test_messwerte_und_ortswahl(self):
        self.assertGreater(ressourcen.messen()["ram_mb"], 0)
        mac = ("Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
               "Pages free:   6400.\nPages active: 9.\nPages inactive:   6400.\n")
        self.assertEqual(ressourcen.ram_mac(mac), 200)
        orte = [{"name": "mac", "kostet": False, "werkzeuge": ["ffmpeg", "blender"], "frei": {"ram_mb": 200}},
                {"name": "gpu", "kostet": True, "werkzeuge": ["ffmpeg", "blender"], "frei": {"ram_mb": 9999}},
                {"name": "cloud", "kostet": False, "werkzeuge": ["ffmpeg"], "frei": {"ram_mb": 9000}}]
        self.assertEqual(ressourcen.waehle_ort({"ram_mb": 500}, ["ffmpeg"], orte), "cloud")
        self.assertIsNone(ressourcen.waehle_ort({"ram_mb": 500}, ["blender"], orte))


if __name__ == "__main__":
    unittest.main()
