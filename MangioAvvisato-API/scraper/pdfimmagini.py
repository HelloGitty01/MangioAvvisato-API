"""Estrae le foto del prodotto da un PDF di richiamo letto da stdin.

Uso: python -m scraper.pdfimmagini CARTELLA_USCITA PREFISSO < documento.pdf

Scrive in CARTELLA_USCITA i file PREFISSO_1.webp, PREFISSO_2.webp... e su stdout
un elenco JSON con nome file, dimensioni e impronta di ogni immagine.

Gira in un processo separato, come l'estrazione del testo: un PDF malformato
non può bloccare lo scraper.

Il modello di richiamo del Ministero ha due spazi per le foto del prodotto
("Inserire immagine uno / due"). Si tengono solo le immagini che possono
esserlo davvero:
- abbastanza grandi (niente icone, timbri, piccoli loghi);
- non troppo allungate (niente intestazioni e strisce decorative);
- non l'intera pagina (PDF scansionati: l'immagine è il documento, non il prodotto);
- non uniformi (riquadri vuoti o bianchi).
Ogni immagine si ricava disegnando la sua area della pagina, così il risultato
è sempre quello che si vede aprendo il PDF, qualunque sia la codifica interna.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pdfplumber
from PIL import ImageStat

PAGINE_MAX = 3
LATO_MIN_PUNTI = 50          # circa 1,8 cm sulla pagina
PIXEL_MIN = 60               # risoluzione originale minima dell'immagine
QUOTA_PAGINA_MAX = 0.55      # oltre questa frazione della pagina è una scansione del documento
ALLUNGAMENTO_MAX = 4.0
LARGHEZZA_USCITA_MAX = 640   # pixel: basta per il sito e per l'app
DPI_MAX = 300
QUALITA_WEBP = 80
IMMAGINI_MAX = 3
VARIAZIONE_MIN = 10          # deviazione standard minima dei grigi: sotto è un riquadro vuoto


def impronta(img) -> str:
    """Impronta percettiva (media 8x8): uguale per la stessa immagine anche
    se ridimensionata o ricompressa. Serve a riconoscere i loghi ripetuti."""
    g = img.convert("L").resize((8, 8))
    pixel = list(g.tobytes())
    media = sum(pixel) / len(pixel)
    bit = "".join("1" if p >= media else "0" for p in pixel)
    return f"{int(bit, 2):016x}"


def candidati(pdf) -> list[tuple]:
    trovati = []
    for n, pagina in enumerate(pdf.pages[:PAGINE_MAX]):
        area_pagina = float(pagina.width * pagina.height)
        for im in pagina.images:
            x0 = max(float(im["x0"]), 0.0)
            top = max(float(im["top"]), 0.0)
            x1 = min(float(im["x1"]), float(pagina.width))
            bottom = min(float(im["bottom"]), float(pagina.height))
            w, h = x1 - x0, bottom - top
            if w < LATO_MIN_PUNTI or h < LATO_MIN_PUNTI:
                continue
            if max(w / h, h / w) > ALLUNGAMENTO_MAX:
                continue
            if w * h > QUOTA_PAGINA_MAX * area_pagina:
                continue
            src = im.get("srcsize") or (0, 0)
            if src and min(src) and min(src) < PIXEL_MIN:
                continue
            trovati.append((n, pagina, (x0, top, x1, bottom), src))
    return trovati


def estrai(dati: bytes, cartella: Path, prefisso: str) -> list[dict]:
    risultati: list[dict] = []
    viste: set[str] = set()
    with pdfplumber.open(io.BytesIO(dati)) as pdf:
        scelti = candidati(pdf)
        # le più grandi, poi nell'ordine in cui compaiono nel documento
        scelti = sorted(scelti, key=lambda c: (c[2][2] - c[2][0]) * (c[2][3] - c[2][1]), reverse=True)
        scelti = sorted(scelti[: IMMAGINI_MAX * 2], key=lambda c: (c[0], c[2][1], c[2][0]))
        for n, pagina, bbox, src in scelti:
            if len(risultati) >= IMMAGINI_MAX:
                break
            larghezza_punti = bbox[2] - bbox[0]
            obiettivo = min(LARGHEZZA_USCITA_MAX, max(src[0] if src and src[0] else LARGHEZZA_USCITA_MAX, 200))
            dpi = max(72, min(DPI_MAX, 72 * obiettivo / larghezza_punti))
            img = pagina.crop(bbox).to_image(resolution=dpi).original.convert("RGB")
            if max(ImageStat.Stat(img.convert("L")).stddev) < VARIAZIONE_MIN:
                continue
            if img.width > LARGHEZZA_USCITA_MAX:
                img = img.resize((LARGHEZZA_USCITA_MAX, round(img.height * LARGHEZZA_USCITA_MAX / img.width)))
            imp = impronta(img)
            if imp in viste:          # la stessa immagine ripetuta nel documento
                continue
            viste.add(imp)
            nome = f"{prefisso}_{len(risultati) + 1}.webp"
            img.save(cartella / nome, "WEBP", quality=QUALITA_WEBP, method=6)
            risultati.append({"file": nome, "larghezza": img.width, "altezza": img.height, "impronta": imp})
    return risultati


def main() -> None:
    cartella, prefisso = Path(sys.argv[1]), sys.argv[2]
    cartella.mkdir(parents=True, exist_ok=True)
    risultati = estrai(sys.stdin.buffer.read(), cartella, prefisso)
    sys.stdout.write(json.dumps(risultati))


if __name__ == "__main__":
    main()
