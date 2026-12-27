"""Freier Speicher auf Linux und macOS sowie Wahl des Ausfuehrungsorts."""
import re
import shutil
import subprocess
import sys


def ram_linux(text):
    return int(re.search(r"MemAvailable:\s+(\d+)", text)[1]) // 1024


def ram_mac(text):
    seite = int(re.search(r"page size of (\d+)", text)[1])
    frei = sum(int(re.search(rf"Pages {n}:\s+(\d+)", text)[1]) for n in ("free", "inactive"))
    return frei * seite // 2**20


def messen(pfad="."):
    if sys.platform == "darwin":
        ram = ram_mac(subprocess.run(["vm_stat"], capture_output=True, text=True, check=True).stdout)
    else:
        with open("/proc/meminfo") as f:
            ram = ram_linux(f.read())
    return {"ram_mb": ram, "platte_mb": shutil.disk_usage(pfad).free // 2**20}


def engpass(bedarf, frei):
    return [f"{k}: {frei[k]} frei, {v} noetig" for k, v in bedarf.items() if frei[k] < v]


def waehle_ort(bedarf, werkzeuge, orte):
    """Erster passender Ort ohne Zusatzkosten, sonst None (= warten)."""
    for o in orte:
        if not o["kostet"] and set(werkzeuge) <= set(o["werkzeuge"]) and not engpass(bedarf, o["frei"]):
            return o["name"]
    return None
