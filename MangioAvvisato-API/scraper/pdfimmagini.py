"""Estrae le foto del prodotto da un PDF di richiamo letto da stdin.

Uso: python -m scraper.pdfimmagini CARTELLA_USCITA PREFISSO < documento.pdf

Scrive in CARTELLA_USCITA i file PREFISSO_1-IMPRONTA.webp, PREFISSO_2-…webp, le loro
miniature in CARTELLA_USCITA/mini/ e su stdout un elenco JSON con nome file,
dimensioni e impronta di ogni immagine.

Gira in un processo separato, come l'estrazione del testo: un PDF malformato
non può bloccare lo scraper.

Il modello di richiamo del Ministero ha due spazi per le foto del prodotto
("Inserire immagine uno / due"). Si tengono solo le immagini che possono
esserlo davvero:
- spezzate in strisce (alcuni programmi salvano così le foto): le strisce
  allineate e contigue si riuniscono prima di ogni valutazione;
- abbastanza grandi (niente icone, timbri, piccoli loghi);
- non troppo allungate (niente intestazioni e strisce decorative);
- non l'intera pagina: se il PDF è la scansione del cartello, l'immagine è il
  documento, non il prodotto; in quel caso si cercano dentro la scansione le
  zone fitte e piene di toni (le foto), ben distinte dal modulo bianco con le
  scritte, e si ritagliano solo quelle;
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
from PIL import Image, ImageChops, ImageFilter, ImageStat

PAGINE_MAX = 3
LATO_MIN_PUNTI = 50          # circa 1,8 cm sulla pagina
PIXEL_MIN = 60               # risoluzione originale minima dell'immagine
QUOTA_PAGINA_MAX = 0.55      # oltre questa frazione della pagina è una scansione del documento
ALLUNGAMENTO_MAX = 4.0
LARGHEZZA_USCITA_MAX = 640   # pixel: basta per il sito e per l'app
DPI_MAX = 300
QUALITA_WEBP = 80
LATO_MINIATURA = 160         # pixel: le miniature negli elenchi si vedono a circa 64 px
QUALITA_MINIATURA = 75
IMMAGINI_MAX = 3
VARIAZIONE_MIN = 10          # deviazione standard minima dei grigi: sotto è un riquadro vuoto

# Ricerca delle foto dentro una scansione (misure in punti, 1 punto = 1 pixel a 72 dpi)
BLOCCO = 6                   # lato dei quadratini in cui si divide la pagina
SOGLIA_BIANCO = 235          # sotto questo grigio il pixel non è carta
DENSITA_FOTO = 0.6           # quota di pixel non bianchi per dire "qui c'è una foto"
RIEMPIMENTO_MIN = 0.6        # quota minima di quadratini "foto" nel riquadro trovato
QUOTA_ZONA_MAX = 0.5         # una zona più grande di metà pagina non è una foto del prodotto


def rifila(grezzi, x0, x1, y0, y1, quota=0.5):
    """Toglie dai bordi del riquadro le righe e colonne poco fitte: la chiusura
    attacca alla foto le scritte vicine ("Inserire immagine due")."""
    def riga(y): return sum(grezzi[y][x0:x1]) / (x1 - x0)
    def colonna(x): return sum(grezzi[y][x] for y in range(y0, y1)) / (y1 - y0)
    cambiato = True
    while cambiato and x1 - x0 > 1 and y1 - y0 > 1:
        cambiato = False
        if riga(y0) < quota: y0 += 1; cambiato = True
        if y1 - y0 > 1 and riga(y1 - 1) < quota: y1 -= 1; cambiato = True
        if colonna(x0) < quota: x0 += 1; cambiato = True
        if x1 - x0 > 1 and colonna(x1 - 1) < quota: x1 -= 1; cambiato = True
    return x0, x1, y0, y1


def zone_foto(img: Image.Image) -> list[tuple[int, int, int, int]]:
    """Riquadri (x0, y0, x1, y1, in pixel di img) delle foto dentro una scansione.

    Le scritte del modulo sono tratti sottili su carta bianca: in ogni
    quadratino i pixel scuri sono pochi. Una foto è fitta di toni ovunque.
    Si segnano i quadratini fitti, si uniscono quelli vicini e si tengono le
    macchie grandi e compatte.
    """
    grigi = img.convert("L")
    larg, alt = grigi.width // BLOCCO, grigi.height // BLOCCO
    if larg < 3 or alt < 3:
        return []
    inchiostro = grigi.point(lambda v: 255 if v < SOGLIA_BIANCO else 0)
    densita = inchiostro.resize((larg, alt), Image.BOX)
    fitti = densita.point(lambda v: 255 if v > DENSITA_FOTO * 255 else 0)
    grezzi = [[fitti.getpixel((x, y)) > 0 for x in range(larg)] for y in range(alt)]
    # chiusura: colma i piccoli buchi dentro le foto (riflessi, zone chiare)
    fitti = fitti.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))
    griglia = [[fitti.getpixel((x, y)) > 0 for x in range(larg)] for y in range(alt)]
    viste = [[False] * larg for _ in range(alt)]
    zone = []
    for y in range(alt):
        for x in range(larg):
            if not griglia[y][x] or viste[y][x]:
                continue
            pila, celle = [(x, y)], []
            viste[y][x] = True
            while pila:
                cx, cy = pila.pop()
                celle.append((cx, cy))
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < larg and 0 <= ny < alt and griglia[ny][nx] and not viste[ny][nx]:
                        viste[ny][nx] = True
                        pila.append((nx, ny))
            xs = [c[0] for c in celle]
            ys = [c[1] for c in celle]
            x0, x1, y0, y1 = rifila(grezzi, min(xs), max(xs) + 1, min(ys), max(ys) + 1)
            if x1 - x0 < 2 or y1 - y0 < 2:
                continue
            celle = [c for c in celle if x0 <= c[0] < x1 and y0 <= c[1] < y1]
            if len(celle) < RIEMPIMENTO_MIN * (x1 - x0) * (y1 - y0):
                continue
            zone.append((x0 * BLOCCO, y0 * BLOCCO, x1 * BLOCCO, y1 * BLOCCO))
    return zone


def impronta(img) -> str:
    """Impronta percettiva (media 8x8): uguale per la stessa immagine anche
    se ridimensionata o ricompressa. Serve a riconoscere i loghi ripetuti."""
    g = img.convert("L").resize((8, 8))
    pixel = list(g.tobytes())
    media = sum(pixel) / len(pixel)
    bit = "".join("1" if p >= media else "0" for p in pixel)
    return f"{int(bit, 2):016x}"


# --- Immagini che non sono foto del prodotto ---------------------------------
# Due casi frequenti che dimensioni e forma non bastano a riconoscere:
# - i loghi fissi del modello (stemma della Repubblica, cartello RASFF), anche
#   ricolorati o in grigio: si confrontano con le immagini di riferimento in
#   scraper/loghi/; tra stemmi e foto vere c'è un distacco netto (sotto 40 /
#   sopra 55 di differenza media);
# - ritagli del modulo o di testi (tabelle, campi azzurri, etichette scritte):
#   tolti lo sfondo bianco o azzurrino dei campi, restano solo tratti sottili
#   di scrittura, che spariscono "erodendo" l'immagine; una foto, anche su
#   fondo bianco, ha sempre una parte piena che resta.
CARTELLA_LOGHI = Path(__file__).resolve().parent / "loghi"
LATO_CONFRONTO = 24
DIFFERENZA_LOGO_MAX = 45     # differenza media (0-255) dai loghi di riferimento
SFONDO_DOCUMENTO_MIN = 0.6   # quota minima di sfondo bianco/azzurrino
PIENO_DOCUMENTO_MAX = 0.003  # quota massima di parti piene: sotto è solo scrittura
_loghi: list = []


def _ridotta(img):
    return img.convert("RGB").resize((LATO_CONFRONTO, LATO_CONFRONTO), Image.LANCZOS)


def _riferimenti() -> list:
    if not _loghi:
        _loghi.extend(_ridotta(Image.open(f)) for f in sorted(CARTELLA_LOGHI.glob("*.png")))
    return _loghi


def e_logo(img) -> bool:
    piccola = _ridotta(img)
    for rif in _riferimenti():
        if sum(ImageStat.Stat(ImageChops.difference(piccola, rif)).mean) / 3 < DIFFERENZA_LOGO_MAX:
            return True
    return False


def e_documento(img) -> bool:
    rgb = img.convert("RGB")
    scala = 256 / max(rgb.size)
    rgb = rgb.resize((max(8, round(rgb.width * scala)), max(8, round(rgb.height * scala))))
    r, _, b = rgb.split()
    bianco = rgb.convert("L").point(lambda v: 255 if v > 215 else 0)
    azzurro = ImageChops.multiply(
        ImageChops.multiply(b.point(lambda v: 255 if v > 200 else 0), r.point(lambda v: 255 if v > 170 else 0)),
        ImageChops.subtract(b, r).point(lambda v: 255 if v > 12 else 0))
    sfondo = ImageChops.lighter(bianco, azzurro)
    totale = rgb.width * rgb.height
    if sfondo.histogram()[255] / totale < SFONDO_DOCUMENTO_MIN:
        return False
    pieno = ImageChops.invert(sfondo).filter(ImageFilter.MinFilter(5))
    return pieno.histogram()[255] / totale < PIENO_DOCUMENTO_MAX


def scarto(img) -> str | None:
    """"logo" o "documento" se l'immagine non è una foto del prodotto, altrimenti None."""
    if e_logo(img):
        return "logo"
    if e_documento(img):
        return "documento"
    return None


TOLLERANZA = 2.0             # punti: margine per dire che due strisce sono allineate e contigue


def riunisci_strisce(riquadri: list[list]) -> list[list]:
    """Unisce le immagini affiancate che formano un'unica foto.

    Ogni riquadro è [x0, top, x1, bottom, larghezza_px, altezza_px]. Due
    riquadri si uniscono se hanno gli stessi bordi sinistro e destro e uno
    finisce dove comincia l'altro (strisce orizzontali), o viceversa
    (strisce verticali)."""
    t = TOLLERANZA
    riquadri = [list(r) for r in riquadri]
    unito = True
    while unito:
        unito = False
        for i in range(len(riquadri)):
            for j in range(i + 1, len(riquadri)):
                a, b = riquadri[i], riquadri[j]
                in_colonna = (abs(a[0] - b[0]) <= t and abs(a[2] - b[2]) <= t
                              and (abs(a[3] - b[1]) <= t or abs(b[3] - a[1]) <= t))
                in_riga = (abs(a[1] - b[1]) <= t and abs(a[3] - b[3]) <= t
                           and (abs(a[2] - b[0]) <= t or abs(b[2] - a[0]) <= t))
                if not (in_colonna or in_riga):
                    continue
                riquadri[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]),
                               a[4] if in_colonna else a[4] + b[4],
                               a[5] + b[5] if in_colonna else a[5]]
                del riquadri[j]
                unito = True
                break
            if unito:
                break
    return riquadri


def candidati(pdf) -> list[tuple]:
    trovati = []
    for n, pagina in enumerate(pdf.pages[:PAGINE_MAX]):
        area_pagina = float(pagina.width * pagina.height)
        grezzi = []
        for im in pagina.images:
            src = im.get("srcsize") or (0, 0)
            grezzi.append([
                max(float(im["x0"]), 0.0), max(float(im["top"]), 0.0),
                min(float(im["x1"]), float(pagina.width)), min(float(im["bottom"]), float(pagina.height)),
                int(src[0] or 0), int(src[1] or 0),
            ])
        for x0, top, x1, bottom, src_w, src_h in riunisci_strisce(grezzi):
            w, h = x1 - x0, bottom - top
            if w <= 0 or h <= 0:
                continue
            if w < LATO_MIN_PUNTI or h < LATO_MIN_PUNTI:
                continue
            if max(w / h, h / w) > ALLUNGAMENTO_MAX:
                continue
            src = (src_w, src_h)
            if w * h > QUOTA_PAGINA_MAX * area_pagina:
                trovati.extend(foto_nella_scansione(n, pagina, (x0, top, x1, bottom), src))
                continue
            if src and min(src) and min(src) < PIXEL_MIN:
                continue
            trovati.append((n, pagina, (x0, top, x1, bottom), src))
    return trovati


def foto_nella_scansione(n, pagina, bbox, src) -> list[tuple]:
    x0, top, x1, bottom = bbox
    area = (x1 - x0) * (bottom - top)
    img = pagina.crop(bbox).to_image(resolution=72).original
    trovate = []
    for zx0, zy0, zx1, zy1 in zone_foto(img):
        # dal pixel della resa a 72 dpi al punto della pagina
        sx, sy = (x1 - x0) / img.width, (bottom - top) / img.height
        z = (x0 + zx0 * sx, top + zy0 * sy, x0 + zx1 * sx, top + zy1 * sy)
        w, h = z[2] - z[0], z[3] - z[1]
        if w < LATO_MIN_PUNTI or h < LATO_MIN_PUNTI or max(w / h, h / w) > ALLUNGAMENTO_MAX:
            continue
        if w * h > QUOTA_ZONA_MAX * area:
            continue
        # risoluzione originale della zona, in proporzione a quella della scansione
        src_zona = (round(src[0] * w / (x1 - x0)), round(src[1] * h / (bottom - top))) if src and src[0] else (0, 0)
        trovate.append((n, pagina, z, src_zona))
    return trovate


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
            if scarto(img):           # stemma, logo del modello o ritaglio di testo
                continue
            viste.add(imp)
            # l'impronta nel nome: se la foto cambia, cambia anche l'indirizzo, e app
            # e browser non mostrano quella vecchia rimasta nella loro cache
            nome = f"{prefisso}_{len(risultati) + 1}-{imp[:8]}.webp"
            img.save(cartella / nome, "WEBP", quality=QUALITA_WEBP, method=6)
            mini = img.copy()
            mini.thumbnail((LATO_MINIATURA, LATO_MINIATURA))
            (cartella / "mini").mkdir(exist_ok=True)
            mini.save(cartella / "mini" / nome, "WEBP", quality=QUALITA_MINIATURA, method=6)
            risultati.append({"file": nome, "larghezza": img.width, "altezza": img.height, "impronta": imp})
    return risultati


def main() -> None:
    cartella, prefisso = Path(sys.argv[1]), sys.argv[2]
    cartella.mkdir(parents=True, exist_ok=True)
    risultati = estrai(sys.stdin.buffer.read(), cartella, prefisso)
    sys.stdout.write(json.dumps(risultati))


if __name__ == "__main__":
    main()
