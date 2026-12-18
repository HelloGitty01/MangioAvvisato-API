import io
from pathlib import Path

import pdfplumber

from scraper import moduli

FIX = Path(__file__).parent / "fixtures"


def test_appiattisce_i_moduli_compilati(tmp_path):
    # Modulo senza "aspetto" dei campi: alcuni visualizzatori Android lo mostrano vuoto.
    pdf = (FIX / "modulo-compilabile-senza-aspetto.pdf").read_bytes()
    percorso = moduli.salva(pdf, "esselunga-prova", tmp_path / "avvisi")
    assert percorso == "avvisi/esselunga-prova.pdf"
    with pdfplumber.open(tmp_path / percorso) as doc:
        pagina = doc.pages[0]
        assert not pagina.annots                       # niente più campi
        testo = pagina.extract_text()
    assert "Pastificio Novella" in testo and "L345A" in testo and "Listeria" in testo


def test_pdf_normale_non_copiato(tmp_path):
    from pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(595, 842)
    buf = io.BytesIO()
    w.write(buf)
    assert moduli.salva(buf.getvalue(), "x", tmp_path) is None
    assert moduli.salva(b"non un pdf", "y", tmp_path) is None


def test_api_punta_alla_copia():
    url = "https://www.esselunga.it/x/ravioli.pdf"
    item = {"id": "e", "pdf_url": url, "pdf_copia": "avvisi/e.pdf",
            "fonti_dettaglio": [{"id": "esselunga", "tipo": "catena", "url": url}]}
    voce = moduli.con_copia(item)["fonti_dettaglio"][0]
    assert voce["url"] == "https://mangioavvisato.it/avvisi/e.pdf"
    assert voce["url_originale"] == url
    assert moduli.con_copia({"id": "f", "fonti_dettaglio": []}) == {"id": "f", "fonti_dettaglio": []}


def test_note_scritte_sopra_la_pagina(tmp_path):
    # Esselunga compila il modello con Anteprima del Mac: i dati sono note FreeText.
    import subprocess
    import sys

    from scraper.parse import parse_pdf_text
    pdf = (FIX / "modulo-con-note.pdf").read_bytes()
    testo = subprocess.run([sys.executable, "-m", "scraper.pdftext"], input=pdf,
                           capture_output=True, check=True).stdout.decode("utf-8")
    assert parse_pdf_text(testo)["motivo_esteso"] == "Presenza di Listeria monocytogenes"
    percorso = moduli.salva(pdf, "nota", tmp_path / "avvisi")
    with pdfplumber.open(tmp_path / percorso) as doc:
        pagina = doc.pages[0]
        assert not pagina.annots                       # note stampate nel contenuto della pagina
        assert "Listeria" in pagina.extract_text()


def test_lotti_in_elenco_sotto():
    from scraper.parse import parse_pdf_text
    testo = ("Lotto di produzione: cfr elenco sotto riportato\n"
             "Data di scadenza o termine minimo di conservazione: cfr elenco sotto riportato\n"
             "Motivo del richiamo:\nPresenza di alcaloidi pirrolizidinici\n"
             "Lotto 346 scadenza 20/12/2026\nLotto 350  scadenza 24/12/2026\n")
    campi = parse_pdf_text(testo)
    assert campi["lotti"] == ["346", "350"]
    assert campi["scadenza"] == "20/12/2026, 24/12/2026"
