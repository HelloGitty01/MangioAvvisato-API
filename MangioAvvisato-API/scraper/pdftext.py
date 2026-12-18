"""Estrae il testo da un PDF letto da stdin e lo scrive su stdout.

Gira in un processo separato: se un PDF malformato manda in loop la libreria,
il processo viene terminato allo scadere del tempo senza bloccare lo scraper.

Alcuni modelli di richiamo sono moduli PDF compilabili, o hanno i dati scritti
come note appoggiate sopra la pagina (per esempio quelli di Esselunga, compilati
con Anteprima del Mac): quei dati non fanno parte del testo della pagina e
l'estrazione normale vede solo le etichette. In quel caso il testo della pagina
si ricostruisce riga per riga mettendo il valore di ogni campo accanto alla sua
etichetta, nella posizione in cui compare sul foglio.
"""

import io
import sys

import pdfplumber
from pdfminer.psparser import PSLiteral
from pdfminer.utils import decode_text

TOLLERANZA_RIGA = 3       # punti: parole con la stessa altezza entro questo margine sono sulla stessa riga


def valore_campo(annot: dict) -> str:
    """Testo scritto in un campo del modulo ("" se vuoto o non di testo)."""
    data = annot.get("data") or {}
    v = data.get("V")
    if v is None or isinstance(v, PSLiteral):   # caselle e pulsanti: /V è un nome, non testo
        return ""
    if isinstance(v, bytes):
        v = decode_text(v)
    return " ".join(str(v).split())


def testo_annotazione(annot: dict) -> str:
    """Testo di un campo del modulo o di una nota scritta sopra la pagina (FreeText)."""
    data = annot.get("data") or {}
    tipo = data.get("Subtype")
    tipo = getattr(tipo, "name", tipo)
    if tipo == "FreeText":
        return " ".join(str(annot.get("contents") or "").split())
    return valore_campo(annot)


def testo_con_campi(page) -> str | None:
    """Testo della pagina con i valori dei campi del modulo e delle note scritte
    sopra la pagina (es. con Anteprima del Mac); None se non ce ne sono."""
    campi = [(a, testo_annotazione(a)) for a in page.annots or []]
    campi = [(a, v) for a, v in campi if v]
    if not campi:
        return None
    righe: list[dict] = []          # {"top", "bottom", "pezzi": [(x0, testo)]}

    def riga_per(top: float, bottom: float) -> dict:
        centro = (top + bottom) / 2
        vicine = [r for r in righe if r["top"] - TOLLERANZA_RIGA <= centro <= r["bottom"] + TOLLERANZA_RIGA]
        if vicine:
            return min(vicine, key=lambda r: abs((r["top"] + r["bottom"]) / 2 - centro))
        r = {"top": top, "bottom": bottom, "pezzi": []}
        righe.append(r)
        return r

    for w in page.extract_words(keep_blank_chars=False, use_text_flow=False):
        r = next((r for r in righe if abs(r["top"] - w["top"]) <= TOLLERANZA_RIGA), None)
        if r is None:
            r = {"top": w["top"], "bottom": w["bottom"], "pezzi": []}
            righe.append(r)
        r["pezzi"].append((w["x0"], w["text"]))
    for a, v in campi:
        riga_per(a["top"], a["bottom"])["pezzi"].append((a["x0"], v))
    righe.sort(key=lambda r: r["top"])
    return "\n".join(" ".join(t for _, t in sorted(r["pezzi"], key=lambda p: p[0])) for r in righe)


def main() -> None:
    data = sys.stdin.buffer.read()
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        # Il modello di richiamo occupa una o due pagine: oltre la quinta non serve.
        pagine = []
        for page in pdf.pages[:5]:
            try:
                testo = testo_con_campi(page)
            except Exception:       # un modulo strano non deve far perdere il testo normale
                testo = None
            pagine.append(testo if testo is not None else (page.extract_text() or ""))
    sys.stdout.buffer.write("\n".join(pagine).encode("utf-8"))


if __name__ == "__main__":
    main()
