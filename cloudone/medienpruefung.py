"""Technische Abnahme eines Videos: messen, bewerten, Pruefbericht mit Hash.

    python3 -m cloudone.medienpruefung video.mp4 [--sekunden 56]
"""
import argparse
import json
import re
import subprocess
import sys

from .register import datei_hash

# Eigene Produktionsziele, keine Plattformvorgaben.
ZIELE = {"breite": 1080, "hoehe": 1920, "fps": "30/1", "lufs": -14.0, "lufs_toleranz": 1.0,
         "spitze_max": -1.0, "kanaele": 2, "schwarz_max": 0.5, "standbild_max": 3.0}


def _lauf(*befehl):
    return subprocess.run(befehl, capture_output=True, text=True, timeout=600)


def messen(datei):
    p = _lauf("ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", datei)
    if p.returncode:
        raise ValueError(f"nicht lesbar: {p.stderr.strip()[:200]}")
    d = json.loads(p.stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    # Bricht beim ersten Dekodierfehler ab und liest Bild und Ton bis zum Ende.
    # Bitfehler, die zufaellig gueltiges H.264 ergeben, zeigt nur der Hashvergleich.
    dek = _lauf("ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", datei, "-progress", "pipe:1", "-f", "null", "-")
    bilder = [int(x) for x in re.findall(r"^frame=(\d+)", dek.stdout, re.M)]
    m = {"datei": str(datei), "sha256": datei_hash(datei), "bytes": int(d["format"]["size"]),
         "sekunden": round(float(d["format"]["duration"]), 3),
         "dekodierung_ok": dek.returncode == 0 and not dek.stderr.strip()
         and (not v or bilder[-1:] == [int(v.get("nb_frames", -1))])}
    if v:
        bild = _lauf("ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-i", datei, "-an", "-vf",
                     "blackdetect=d=0.1,freezedetect=n=-60dB:d=1,blurdetect,blockdetect", "-f", "null", "-").stderr
        zahl = lambda muster: [float(x) for x in re.findall(muster, bild)]
        starts, enden = zahl(r"freeze_start: ([\d.]+)"), zahl(r"freeze_end: ([\d.]+)")
        enden += [m["sekunden"]] * (len(starts) - len(enden))
        m["bild"] = {"codec": v["codec_name"], "breite": v["width"], "hoehe": v["height"],
                     "fps": v["r_frame_rate"], "pixelformat": v["pix_fmt"],
                     "farbe": [v.get(k) for k in ("color_primaries", "color_transfer", "color_space")],
                     "kbit_s": int(v.get("bit_rate", 0)) // 1000,
                     "schwarz_s": round(sum(zahl(r"black_duration:([\d.]+)")), 2),
                     "standbild_s": round(max((e - s for s, e in zip(starts, enden)), default=0.0), 2),
                     "unschaerfe": round((zahl(r"blur mean: ([\d.]+)") or [0])[0], 2),
                     "bloecke": round((zahl(r"block mean: ([\d.]+)") or [0])[0], 2)}
    if a:
        ton = _lauf("ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-i", datei, "-vn", "-af",
                    "ebur128=peak=true", "-f", "null", "-").stderr.rsplit("Summary:", 1)[-1]
        wert = lambda muster: float(re.search(muster, ton)[1])
        m["ton"] = {"codec": a["codec_name"], "kanaele": a["channels"], "hz": int(a["sample_rate"]),
                    "lufs": wert(r"I:\s+(-?[\d.]+|-inf)"), "lra": wert(r"LRA:\s+(-?[\d.]+|-inf)"),
                    "spitze_dbtp": wert(r"Peak:\s+(-?[\d.]+|-inf)")}
    return m


def bewerten(m, ziele=None, sekunden=None):
    z = {**ZIELE, **(ziele or {})}
    f = [] if m["dekodierung_ok"] else ["Dekodierfehler"]
    b, t = m.get("bild"), m.get("ton")
    if not b:
        f.append("Bildspur fehlt")
    else:
        if (b["breite"], b["hoehe"], b["fps"]) != (z["breite"], z["hoehe"], z["fps"]):
            f.append(f"Format {b['breite']}x{b['hoehe']} mit {b['fps']} fps")
        if b["pixelformat"] != "yuv420p":
            f.append(f"Pixelformat {b['pixelformat']}")
        if b["farbe"] != ["bt709"] * 3:
            f.append("Farbraum nicht als bt709 gekennzeichnet")
        if b["schwarz_s"] > z["schwarz_max"]:
            f.append(f"{b['schwarz_s']} s Schwarzbild")
        if b["standbild_s"] > z["standbild_max"]:
            f.append(f"{b['standbild_s']} s Standbild")
    if not t:
        f.append("Tonspur fehlt")
    else:
        if t["kanaele"] != z["kanaele"]:
            f.append(f"{t['kanaele']} Tonkanal/-kanaele")
        if not abs(t["lufs"] - z["lufs"]) <= z["lufs_toleranz"]:
            f.append(f"Lautheit {t['lufs']} LUFS")
        if t["spitze_dbtp"] > z["spitze_max"]:
            f.append(f"Spitze {t['spitze_dbtp']} dBTP")
    if sekunden and abs(m["sekunden"] - sekunden) > 0.2:
        f.append(f"Dauer {m['sekunden']} s")
    return f


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("datei")
    p.add_argument("--sekunden", type=float)
    a = p.parse_args()
    m = messen(a.datei)
    m["maengel"] = bewerten(m, sekunden=a.sekunden)
    print(json.dumps(m, ensure_ascii=False, indent=2))
    sys.exit(bool(m["maengel"]))
