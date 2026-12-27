"""Katalog der Schritte und Ablaeufe. Kombinationen entstehen nur als Entwurf."""
import json
import subprocess
from collections import deque
from pathlib import Path

from .register import datei_hash
from .ressourcen import engpass, messen

BEDARF = {"ram_mb": 500, "platte_mb": 500}


def _ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *map(str, args)],
                   check=True, timeout=300, capture_output=True, text=True)


def testbild(ein, ziel, e):
    d = e["sekunden"]
    _ff("-f", "lavfi", "-i", f"testsrc2=s=1280x720:r=25:d={d}", "-f", "lavfi", "-i",
        f"sine=f=440:d={d}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", ziel)


def hochformat(ein, ziel, e):
    _ff("-i", ein, "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", ziel)


# Name: (Eingangsart, Ausgangsart, Funktion)
SCHRITTE = {
    "testbild": ("nichts", "video", testbild),
    "hochformat": ("video", "video_9x16", hochformat),
}
GEPRUEFT = {"testclip_9x16": ["testbild", "hochformat"]}


def kombinieren(von, nach):
    """Kuerzeste Kette vorhandener Schritte, immer mit Status entwurf."""
    offen, gesehen = deque([(von, [])]), {von}
    while offen:
        art, kette = offen.popleft()
        if art == nach and kette:
            return {"schritte": kette, "status": "entwurf"}
        for name, (e, a, _) in SCHRITTE.items():
            if e == art and a not in gesehen:
                gesehen.add(a)
                offen.append((a, kette + [name]))
    return None


def ausfuehren(reg, nr, wer, ordner, frei=None):
    """Fuehrt einen geprueften Ablauf aus; fertige Schritte werden nicht wiederholt."""
    name = reg.auftrag(nr)["inhalt"]["ablauf"]
    if name not in GEPRUEFT:
        raise PermissionError(f"{name} ist kein gepruefter Ablauf")
    ordner = Path(ordner).resolve()
    ordner.mkdir(parents=True, exist_ok=True)
    mangel = engpass(BEDARF, frei or messen(ordner))
    if mangel:
        raise ResourceWarning("; ".join(mangel))
    marke, stand = reg.uebernehmen(nr, wer)
    eingaben, ein, gelaufen = reg.auftrag(nr)["inhalt"]["eingaben"], None, []
    try:
        for schritt in GEPRUEFT[name]:
            alt = stand.get(schritt)
            if not (alt and Path(alt["datei"]).is_file() and datei_hash(alt["datei"]) == alt["sha256"]):
                # Eigener Dateiname je Uebernahme: ein verdraengter Lauf ueberschreibt nichts.
                ziel = ordner / f"{schritt}-{marke[:8]}.mp4"
                SCHRITTE[schritt][2](ein, ziel, eingaben)
                stand[schritt] = {"datei": str(ziel), "sha256": datei_hash(ziel)}
                reg.zwischenstand(nr, marke, stand)
                gelaufen.append(schritt)
            ein = stand[schritt]["datei"]
    except (subprocess.SubprocessError, OSError, KeyError) as f:
        reg.fehlschlag(nr, marke, (getattr(f, "stderr", None) or repr(f)).strip()[:500])
        raise
    reg.abgeben(nr, marke, [stand[GEPRUEFT[name][-1]]])
    return gelaufen


def kontrolle_9x16(a):
    """Unabhaengige Messung mit ffprobe statt Vertrauen in den Bearbeiter."""
    p = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json",
                        a["belege"][0]["datei"]], capture_output=True, text=True, timeout=60)
    if p.returncode:
        return ["Datei nicht lesbar"]
    d = json.loads(p.stdout)
    art = {s["codec_type"]: s for s in d["streams"]}
    m, v = [], art.get("video", {})
    if (v.get("width"), v.get("height")) != (1080, 1920):
        m.append("nicht 1080x1920")
    if "audio" not in art:
        m.append("Tonspur fehlt")
    if abs(float(d["format"]["duration"]) - a["inhalt"]["eingaben"]["sekunden"]) > 0.2:
        m.append("Dauer weicht ab")
    return m
