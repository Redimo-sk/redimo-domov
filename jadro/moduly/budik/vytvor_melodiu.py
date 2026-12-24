#!/usr/bin/env python3
"""Melódia budíka zo sínusov. Dáva vždy rovnaký súbor, bez cudzích nahrávok.

  vytvor_melodiu.py CIEL.wav

V Home Assistante patrí na /media/redimo_domov/budik.wav, odkiaľ ho reproduktor číta ako
media-source://media_source/local/redimo_domov/budik.wav.
"""
import io
import math
import sys
import wave
from pathlib import Path

VZORKOVANIE = 11025
DLZKA = 8.8                                   # sekundy; celý súbor má menej ako 200 kB
# Začiatok v sekundách a výška v Hz: pokojný rozložený akord C dur, hore a späť.
TONY = ((0.0, 523.25), (0.6, 659.26), (1.2, 783.99), (1.8, 1046.50), (3.0, 783.99), (3.6, 1046.50), (4.2, 1318.51),
        (5.4, 1046.50), (6.0, 783.99), (6.6, 659.26))
ALIKVOTY = ((1, 1.0), (2, 0.25), (3, 0.08))   # základ a dva tichšie vyššie tóny, znie ako zvonkohra
NABEH, DOZNENIE = 0.03, 0.75                  # tón sa začne mäkko a pomaly doznie
SPICKA = 0.8                                  # z najväčšej možnej hlasitosti súboru


def vzorky() -> list:
    zvuk = [0.0] * int(VZORKOVANIE * DLZKA)
    for zaciatok, vyska in TONY:
        prva = int(zaciatok * VZORKOVANIE)
        for i in range(prva, len(zvuk)):
            t = (i - prva) / VZORKOVANIE
            obal = min(t / NABEH, 1.0) * math.exp(-t / DOZNENIE)
            zvuk[i] += obal * sum(sila * math.sin(2 * math.pi * vyska * n * t) for n, sila in ALIKVOTY)
    koniec = int(0.2 * VZORKOVANIE)           # posledné chvíle stíchnu do nuly, aby súbor neskončil lupnutím
    for i in range(koniec):
        zvuk[-1 - i] *= i / koniec
    najviac = max(abs(x) for x in zvuk)
    return [round(x / najviac * SPICKA * 32767) for x in zvuk]


def melodia() -> bytes:
    von = io.BytesIO()
    with wave.open(von, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(VZORKOVANIE)
        w.writeframes(b"".join(x.to_bytes(2, "little", signed=True) for x in vzorky()))
    return von.getvalue()


def main(argv: list) -> int:
    if len(argv) != 1:
        print("Použitie: vytvor_melodiu.py CIEL.wav", file=sys.stderr)
        return 2
    Path(argv[0]).write_bytes(melodia())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
