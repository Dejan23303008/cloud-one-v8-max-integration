import random
import subprocess
import tempfile
import unittest
from pathlib import Path

from cloudone.medienpruefung import bewerten, messen


def clip(ziel, bild="testsrc2=s=1080x1920:r=30:d=2", db=-14.0, kanal="stereo|c0=c0|c1=c0", extra=()):
    # pan statt aformat: die Standardwandlung Mono -> Stereo senkt den Pegel um 3 dB.
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", bild, "-f", "lavfi", "-i",
                    "sine=f=1000:r=48000:d=2", "-af", f"volume={db + 18}dB,pan={kanal}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "35", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-b:a", "192k", *extra, str(ziel)], check=True)


BT709 = ("-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709")


class Abnahme(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.p = Path(t.name) / "a.mp4"

    def test_guter_clip_besteht(self):
        clip(self.p, extra=BT709)
        m = messen(self.p)
        self.assertEqual(bewerten(m, sekunden=2), [], m)

    def test_maengel_werden_erkannt(self):
        clip(self.p, "color=black:s=720x1280:r=25:d=2", db=-30, kanal="mono|c0=c0")
        text = " | ".join(bewerten(messen(self.p), {"standbild_max": 1.0}, 9))
        for wort in ("720x1280", "bt709", "Schwarzbild", "Standbild", "1 Tonkanal", "Lautheit", "Dauer"):
            self.assertIn(wort, text)

    def test_beschaedigte_datei_faellt_auf(self):
        clip(self.p, extra=BT709)
        b = bytearray(self.p.read_bytes())
        mitte = len(b) // 2
        b[mitte:mitte + 20000] = random.Random(1).randbytes(20000)
        self.p.write_bytes(b)
        self.assertIn("Dekodierfehler", bewerten(messen(self.p)))


if __name__ == "__main__":
    unittest.main()
