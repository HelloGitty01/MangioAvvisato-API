"""Copie "appiattite" dei moduli PDF compilabili delle catene.

Alcune catene pubblicano il richiamo come modulo PDF compilabile, o con i dati
scritti come note appoggiate sopra la pagina (Esselunga, compilato con Anteprima
del Mac): i dati non fanno parte del testo della pagina.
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


def _note_scritte(pagina) -> list:
    """Note di testo appoggiate sulla pagina (FreeText) con un aspetto disegnabile."""
    note = []
    for a in pagina.get("/Annots") or []:
        a = a.get_object()
        if a.get("/Subtype") != "/FreeText":
            continue
        aspetto = (a.get("/AP") or {}).get("/N")
        if aspetto is not None and hasattr(aspetto.get_object(), "get_data"):
            note.append(a)
    return note


def _moltiplica(m1, m2):
    a, b, c, d, e, f = m1
    A, B, C, D, E, F = m2
    return [a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D, e * A + f * C + E, e * B + f * D + F]


def _stampa_note(w, pagina) -> bool:
    """Disegna l'aspetto delle note FreeText nel contenuto della pagina (come
    fa un visualizzatore, PDF 32000 §12.5.5) e le toglie come annotazioni."""
    from pypdf.generic import ArrayObject, ContentStream, DictionaryObject, NameObject

    note = _note_scritte(pagina)
    if not any(str(a.get("/Contents") or "").strip() for a in note):
        return False
    risorse = pagina.setdefault(NameObject("/Resources"), DictionaryObject())
    risorse = risorse.get_object()
    xobj = risorse.setdefault(NameObject("/XObject"), DictionaryObject()).get_object()
    comandi = []
    for n, a in enumerate(note):
        aspetto = a["/AP"]["/N"]
        stream = aspetto.get_object()
        x1, y1, x2, y2 = (float(v) for v in a["/Rect"])
        bx1, by1, bx2, by2 = (float(v) for v in stream.get("/BBox", [0, 0, 0, 0]))
        matrice = [float(v) for v in stream.get("/Matrix", [1, 0, 0, 1, 0, 0])]
        angoli = [(bx1, by1), (bx2, by1), (bx1, by2), (bx2, by2)]
        tx = [(x * matrice[0] + y * matrice[2] + matrice[4], x * matrice[1] + y * matrice[3] + matrice[5]) for x, y in angoli]
        tx1, tx2 = min(p[0] for p in tx), max(p[0] for p in tx)
        ty1, ty2 = min(p[1] for p in tx), max(p[1] for p in tx)
        if tx2 - tx1 <= 0 or ty2 - ty1 <= 0:
            continue
        sx, sy = (x2 - x1) / (tx2 - tx1), (y2 - y1) / (ty2 - ty1)
        cm = _moltiplica(matrice, [sx, 0, 0, sy, x1 - tx1 * sx, y1 - ty1 * sy])
        nome = f"/MAnota{n}"
        xobj[NameObject(nome)] = aspetto if hasattr(aspetto, "idnum") else w._add_object(stream)
        cm_txt = " ".join(f"{v:.5f}" for v in cm)
        comandi.append(f"q {cm_txt} cm {nome} Do Q")
    if not comandi:
        return False
    esistente = pagina.get_contents()
    testo = (esistente.get_data() if esistente is not None else b"")
    nuovo = ContentStream(None, w)
    nuovo.set_data(b"q\n" + testo + b"\nQ\n" + "\n".join(comandi).encode("ascii") + b"\n")
    pagina.replace_contents(nuovo)
    tolte = {id(a) for a in note}
    resto = [a for a in pagina["/Annots"] if id(a.get_object()) not in tolte]
    if resto:
        pagina[NameObject("/Annots")] = ArrayObject(resto)
    else:
        del pagina["/Annots"]
    return True


def appiattisci(pdf: bytes) -> bytes | None:
    """PDF con i valori dei campi e le note stampati sulla pagina; None se non ce n'è bisogno."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, NameObject

    valori = valori_modulo(pdf)
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    cambiato = False
    for pagina in w.pages:
        if valori:
            w.update_page_form_field_values(pagina, valori, auto_regenerate=False, flatten=True)
            annotazioni = pagina.get("/Annots")
            if annotazioni:
                resto = [a for a in annotazioni if a.get_object().get("/Subtype") != "/Widget"]
                if resto:
                    pagina[NameObject("/Annots")] = ArrayObject(resto)
                else:
                    del pagina["/Annots"]
            cambiato = True
        cambiato = _stampa_note(w, pagina) or cambiato
    if not cambiato:
        return None
    if valori and "/AcroForm" in w._root_object:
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
