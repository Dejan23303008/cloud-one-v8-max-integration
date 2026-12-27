import argparse
import json
import subprocess
import sys

from .ablaeufe import ausfuehren, kontrolle_9x16
from .register import Konflikt, Register

p = argparse.ArgumentParser(prog="cloudone")
p.add_argument("--db", default="register.sqlite")
s = p.add_subparsers(dest="was", required=True)
s.add_parser("senden", help="JSON-Zeilen von der Standardeingabe einlesen")
s.add_parser("export", help="alle Nachrichten als JSON-Zeilen")
for name, felder in {"status": ["auftrag"], "posteingang": ["wer"], "quittieren": ["id", "wer"],
                     "arbeiten": ["auftrag", "wer", "ordner"], "pruefen": ["auftrag", "wer"]}.items():
    q = s.add_parser(name)
    for f in felder:
        q.add_argument(f)
a = p.parse_args()
r = Register(a.db)
try:
    if a.was == "senden":
        for zeile in filter(str.strip, sys.stdin):
            print(r.senden(json.loads(zeile)))
    elif a.was == "export":
        print("\n".join(r.export()))
    elif a.was == "status":
        d = r.auftrag(a.auftrag)
        d.pop("marke")
        print(json.dumps(d, ensure_ascii=False, indent=2))
    elif a.was == "posteingang":
        print(json.dumps(r.posteingang(a.wer), ensure_ascii=False, indent=2))
    elif a.was == "quittieren":
        r.quittieren(a.id, a.wer)
        print("quittiert")
    elif a.was == "arbeiten":
        print("ausgefuehrt:", ausfuehren(r, a.auftrag, a.wer, a.ordner))
    else:
        maengel = r.pruefen(a.auftrag, a.wer, kontrolle_9x16)
        print("Maengel: " + "; ".join(maengel) if maengel else "bestanden")
        sys.exit(bool(maengel))
except (Konflikt, ValueError, PermissionError, ResourceWarning) as f:
    sys.exit(f"abgelehnt: {f}")
except (subprocess.SubprocessError, OSError) as f:
    sys.exit(f"fehlgeschlagen: {getattr(f, 'stderr', None) or f}")
