# Erfahrungen aus Produktionen

Je Eintrag: Problem, Ursache, was geholfen hat. Nur geprüfte Fälle eintragen.

| Problem | Ursache | Lösung |
|---|---|---|
| Video misst als Mono −16,6 LUFS und wirkt zu leise | Dieselbe Spur misst auf zwei Kanälen 3 LU lauter | Erst auf Stereo bringen, dann messen und anpassen |
| Ton nach Mono-zu-Stereo 3 dB leiser | Standardwandlung von FFmpeg senkt den Pegel | `pan=stereo\|c0=c0\|c1=c0` statt `aformat` oder `-ac 2` |
| Farben können je nach Abspielgerät abweichen | Farbraum in der Datei nicht angegeben | bt709 beim Lesen und Schreiben ausdrücklich setzen |
| Komma großer Zahlen ragt in die Zeile darunter | Zeilenabstand nur nach Ziffernhöhe berechnet | Abstand nach der Unterlänge des Kommas berechnen |
| Untertitel auf dem Handy zu klein | 28 px Schrift bei 1080 px Breite | Mindestens 42 px, höchstens zwei Zeilen |
| Untertitel liegen im Bereich der App-Bedienung | Quellenangabe stand darüber | Untertitel über die Quellenangabe setzen |
| Beschädigte Testdatei fällt beim Dekodieren nicht auf | Lauter Einsen sind zufällig gültiges H.264 | Bildanzahl und Hash zusätzlich prüfen |

## Prüfen

    python3 -m cloudone.medienpruefung video.mp4 --sekunden 56

Die Grenzwerte in `ZIELE` sind eigene Produktionsziele, keine Plattformvorgaben. Nicht gemessen werden
Lippensynchronität, Verständlichkeit für Menschen und inhaltliche Richtigkeit.
