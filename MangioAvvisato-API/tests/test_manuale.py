import base64
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scraper import manuale
from scraper.connettori import esselunga
from scraper.fetch import BlockedError

FIX = Path(__file__).parent / "fixtures"
PDF_URL = "https://www.esselunga.it/media/x/pdf/ravioli-borragine.pdf"
LISTA = f"""<html><body><div class="cmp-teaser"><div class="cmp-teaser__title">Richiamo prodotto</div>
<div class="cmp-teaser__description">Ravioli alla borragine</div><a href="{PDF_URL}">Scarica</a></div>
<div class="cmp-teaser"><div class="cmp-teaser__title">Richiamo prodotto</div>
<div class="cmp-teaser__description">Vecchio</div><a href="https://www.esselunga.it/media/x/pdf/vecchio.pdf">x</a></div></body></html>"""


class Bloccato:
    def get(self, url, **kw):
        raise BlockedError(f"Accesso bloccato dalla protezione anti-bot: {url} (ultimo stato HTTP None)")


def scrivi(cartella, creato, nome="esselunga-2026-12-29-10-00.json"):
    pdf = (FIX / "modulo-con-note.pdf").read_bytes()
    dati = {"catena": "esselunga", "creato": creato.isoformat(), "pagina": esselunga.PAGINA,
            "html": LISTA, "pdf": {PDF_URL: base64.b64encode(pdf).decode()}}
    (cartella / nome).write_text(json.dumps(dati), encoding="utf-8")


def test_sito_bloccato_usa_la_raccolta(tmp_path, monkeypatch):
    monkeypatch.setattr(manuale, "CARTELLA", tmp_path)
    monkeypatch.setattr(manuale.piu_recente, "__defaults__", (tmp_path, None))
    scrivi(tmp_path, datetime.now(timezone.utc) - timedelta(hours=2))
    c = esselunga.Esselunga()
    avvisi = c.scopri(Bloccato())
    assert [a.titolo for a in avvisi] == ["Ravioli alla borragine", "Vecchio"]
    record = c.elabora(Bloccato(), avvisi[0])
    assert "Listeria" in json.dumps(record, ensure_ascii=False)
    assert record["id"] == "esselunga-ravioli-borragine"
    with pytest.raises(BlockedError):        # PDF non raccolto: si riprova più avanti
        c.elabora(Bloccato(), avvisi[1])


def test_senza_raccolta_resta_l_errore(tmp_path, monkeypatch):
    monkeypatch.setattr(manuale.piu_recente, "__defaults__", (tmp_path, None))
    with pytest.raises(BlockedError):
        esselunga.Esselunga().scopri(Bloccato())


def test_raccolte_scadute_cancellate(tmp_path):
    scrivi(tmp_path, datetime.now(timezone.utc) - timedelta(days=8), "esselunga-vecchia.json")
    assert manuale.piu_recente("esselunga", tmp_path) is None
    assert not (tmp_path / "esselunga-vecchia.json").exists()


def test_pagina_segnalibro_aggiornata():
    from scraper import strumenti
    js = (strumenti.CARTELLA / "raccogli-esselunga.js").read_text(encoding="utf-8")
    assert (strumenti.CARTELLA / "esselunga.html").read_text(encoding="utf-8") == strumenti.pagina(js), \
        "rigenera la pagina con: python -m scraper.strumenti"
