"""Foto del prodotto prese dal PDF del richiamo.

Le immagini si salvano in data/immagini/ (accanto all'archivio, così restano
anche quando il PDF originale non è più online) e si pubblicano in
public/immagini/. Nel record il campo "immagini" le elenca:

    "immagini": [{"file": "immagini/<id>_1-<impronta>.webp", "miniatura": "immagini/mini/<id>_1-<impronta>.webp",
                  "larghezza": 640, "altezza": 480, "impronta": "..."}]

"file" e "miniatura" sono relativi alla radice del sito. Un campo assente significa "PDF non
ancora esaminato"; una lista vuota "nessuna foto nel documento".
"""

from __future__ import annotations

import glob
import json
import logging
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

log = logging.getLogger("mangioavvisato")

CARTELLA_PUBBLICA = "immagini"

# Un'immagine identica in molti richiami diversi è un logo aziendale o un
# elemento del modello, non la foto di un prodotto: sul sito non si mostra.
RIPETIZIONI_LOGO = 4


CARTELLA_MINI = "mini"


def _vecchie(cartella: Path, rid: str) -> list[str]:
    nome = f"{glob.escape(rid)}_[0-9]*.webp"     # <id>_1.webp e <id>_1-<impronta>.webp
    return glob.glob(str(cartella / nome)) + glob.glob(str(cartella / CARTELLA_MINI / nome))


def salva(pdf: bytes, rid: str, cartella: Path, timeout: int = 90) -> list[dict]:
    """Estrae le foto dal PDF (in un processo separato) e le salva in cartella,
    sostituendo quelle già presenti per lo stesso richiamo."""
    with tempfile.TemporaryDirectory() as tmp:
        risultato = subprocess.run(
            [sys.executable, "-m", "scraper.pdfimmagini", tmp, rid],
            input=pdf,
            capture_output=True,
            timeout=timeout,
            check=True,
            cwd=str(Path(__file__).resolve().parent.parent),
        )
        trovate = json.loads(risultato.stdout.decode("utf-8") or "[]")
        (cartella / CARTELLA_MINI).mkdir(parents=True, exist_ok=True)
        for f in _vecchie(cartella, rid):
            Path(f).unlink(missing_ok=True)
        risultato = []
        for im in trovate:
            shutil.move(str(Path(tmp) / im["file"]), str(cartella / im["file"]))
            voce = {**im, "file": f"{CARTELLA_PUBBLICA}/{im['file']}"}
            mini = Path(tmp) / CARTELLA_MINI / im["file"]
            if mini.exists():
                shutil.move(str(mini), str(cartella / CARTELLA_MINI / im["file"]))
                voce["miniatura"] = f"{CARTELLA_PUBBLICA}/{CARTELLA_MINI}/{im['file']}"
            risultato.append(voce)
    return risultato


def salva_foto(dati: bytes, rid: str, cartella: Path) -> list[dict]:
    """Salva un'immagine scaricata (JPEG, PNG, WebP) come foto del richiamo, con miniatura,
    nello stesso formato delle foto estratte dai PDF."""
    import io

    from PIL import Image, ImageStat

    from .pdfimmagini import (LARGHEZZA_USCITA_MAX, LATO_MINIATURA, QUALITA_MINIATURA, QUALITA_WEBP, VARIAZIONE_MIN,
                              impronta, scarto)
    img = Image.open(io.BytesIO(dati))
    img.load()
    img = img.convert("RGB")
    if max(ImageStat.Stat(img.convert("L")).stddev) < VARIAZIONE_MIN or scarto(img):
        return []
    if img.width > LARGHEZZA_USCITA_MAX:
        img = img.resize((LARGHEZZA_USCITA_MAX, round(img.height * LARGHEZZA_USCITA_MAX / img.width)))
    (cartella / CARTELLA_MINI).mkdir(parents=True, exist_ok=True)
    for f in _vecchie(cartella, rid):
        Path(f).unlink(missing_ok=True)
    nome = f"{rid}_1-{impronta(img)[:8]}.webp"
    img.save(cartella / nome, "WEBP", quality=QUALITA_WEBP, method=6)
    mini = img.copy()
    mini.thumbnail((LATO_MINIATURA, LATO_MINIATURA))
    mini.save(cartella / CARTELLA_MINI / nome, "WEBP", quality=QUALITA_MINIATURA, method=6)
    return [{"file": f"{CARTELLA_PUBBLICA}/{nome}", "miniatura": f"{CARTELLA_PUBBLICA}/{CARTELLA_MINI}/{nome}",
             "larghezza": img.width, "altezza": img.height, "impronta": impronta(img)}]


def impronte_ripetute(items: list[dict]) -> set[str]:
    """Impronte presenti in troppi richiami diversi (loghi, elementi grafici fissi)."""
    conta: Counter[str] = Counter()
    for item in items:
        conta.update({im.get("impronta") for im in item.get("immagini") or [] if im.get("impronta")})
    return {imp for imp, n in conta.items() if n >= RIPETIZIONI_LOGO}


def da_mostrare(item: dict, escluse: set[str]) -> list[dict]:
    """Foto da mostrare: né loghi ripetuti né immagini scartate (campo "scarto",
    vedi pdfimmagini.scarto: segnato sulle foto estratte prima di quel controllo)."""
    return [im for im in item.get("immagini") or []
            if im.get("file") and not im.get("scarto") and im.get("impronta") not in escluse]
