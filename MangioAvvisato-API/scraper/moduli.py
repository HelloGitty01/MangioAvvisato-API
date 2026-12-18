"""Copie "appiattite" dei moduli PDF compilabili delle catene.

Alcune catene (per esempio Esselunga) pubblicano il richiamo come modulo PDF
compilabile: i dati stanno nei campi del modulo e non nel testo della pagina.
Il browser li mostra, ma diversi visualizzatori PDF su Android mostrano il
modulo vuoto. Per questi avvisi si salva una copia con i valori stampati sulla
pagina (senza campi) e il collegamento "Avviso originale" dell'API punta a
quella copia; l'indirizzo della catena resta in "url_originale".
"""

from __future__ import annotations

import io
import logging
from pathlib import Path

log = logging.getLogger(__name__)

CARTELLA_PUBBLICA = "avvisi"
SITO = "https://mangioavvisato.it/"


def valori_modulo(pdf: bytes) -> dict:
    """Campi compilati del modulo ({} se il PDF non è un modulo o è vuoto)."""
    from pypdf import PdfReader
    try:
        campi = PdfReader(io.BytesIO(pdf)).get_fields() or {}
    except Exception:  # noqa: BLE001 - PDF strano: nessun modulo
        return {}
    valori = {}
    for nome, campo in campi.items():
        v = campo.get("/V")
        if v is None or str(v).startswith("/"):   # caselle e pulsanti: /V è un nome
            continue
        if str(v).strip():
            valori[nome] = v
    return valori


def appiattisci(pdf: bytes) -> bytes | None:
    """PDF con i valori dei campi stampati sulla pagina; None se non è un modulo compilato."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, NameObject

    valori = valori_modulo(pdf)
    if not valori:
        return None
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    for pagina in w.pages:
        w.update_page_form_field_values(pagina, valori, auto_regenerate=False, flatten=True)
        annotazioni = pagina.get("/Annots")
        if annotazioni:
            resto = [a for a in annotazioni if a.get_object().get("/Subtype") != "/Widget"]
            if resto:
                pagina[NameObject("/Annots")] = ArrayObject(resto)
            else:
                del pagina["/Annots"]
    if "/AcroForm" in w._root_object:
        del w._root_object["/AcroForm"]
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def salva(pdf: bytes, rid: str, cartella: Path) -> str | None:
    """Salva la copia appiattita in cartella/<id>.pdf; restituisce il percorso pubblico."""
    try:
        piatto = appiattisci(pdf)
    except Exception as exc:  # noqa: BLE001 - la copia è un di più
        log.warning("Modulo PDF non appiattito per %s: %s", rid, exc)
        return None
    if piatto is None:
        return None
    cartella.mkdir(parents=True, exist_ok=True)
    (cartella / f"{rid}.pdf").write_bytes(piatto)
    return f"{CARTELLA_PUBBLICA}/{rid}.pdf"


def con_copia(item: dict, sito: str = SITO) -> dict:
    """Nel dato pubblico, la voce della catena punta alla copia appiattita."""
    copia = item.get("pdf_copia")
    if not copia:
        return item
    voci = []
    for v in item.get("fonti_dettaglio") or []:
        if v.get("tipo") == "catena" and v.get("url") and v.get("url") == item.get("pdf_url"):
            v = {**v, "url": sito + copia, "url_originale": v["url"]}
        voci.append(v)
    return {**item, "fonti_dettaglio": voci}
