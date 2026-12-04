"""Connettori delle catene, provati sulle pagine e sui PDF reali raccolti dalla ricognizione."""

import types
from datetime import date
from pathlib import Path

import pytest

from scraper.connettori import carrefour, comuni, conad, esselunga, iper, todis, unes
from scraper.connettori.base import Avviso
from scraper.connettori.comuni import AvvisoScartato
from scraper.store import Store

FIX = Path(__file__).parent / "fixtures" / "catene"


def leggi(nome):
    return (FIX / nome).read_text(encoding="utf-8")


# --- Esselunga --------------------------------------------------------------

def test_esselunga_elenco():
    avvisi = esselunga.avvisi_da_html(leggi("esselunga.html"))
    assert len(avvisi) > 80                                     # oltre cento riquadri, raggruppati per PDF
    assert all(a.url.startswith("https://www.esselunga.it/") and ".pdf" in a.url.lower() for a in avvisi)
    assert all(a.data is None for a in avvisi)                   # la pagina non ha date
    latte = next(a for a in avvisi if "uuid4054014" in a.url)    # un cartello per più prodotti
    assert len(latte.extra["prodotti"]) >= 5 and any("Aptamil" in p for p in latte.extra["prodotti"])


def test_esselunga_modello_e_non_alimentari(monkeypatch):
    c = esselunga.Esselunga()
    monkeypatch.setattr(esselunga, "scarica_testo_pdf", lambda f, url: leggi("minestrone.txt"))
    r = c.elabora(None, Avviso(url="https://www.esselunga.it/x/cartello_minestrone.pdf", titolo="Minestrone", extra={"prodotti": ["Minestrone - Zuppa Toscana 500 g"]}))
    assert r["id"] == "esselunga-cartello-minestrone" and r["fonti"] == ["esselunga"]
    assert r["data_pubblicazione"] == "2026-10-07" and r["marca"] == "ORTONATURA S.A.C.A R.L."
    assert r["dettagli"]["lotti"] == ["0510"] and r["categoria_rischio"] == "allergeni"
    assert r["titolo"] == "Minestrone - Zuppa Toscana 500 g" and r["pdf_url"].endswith(".pdf")
    # gli adesivi per sabbia (amianto) non sono un alimento: niente modello, scartato
    monkeypatch.setattr(esselunga, "scarica_testo_pdf", lambda f, url: leggi("sands-sticker.txt"))
    with pytest.raises(AvvisoScartato):
        c.elabora(None, Avviso(url="https://www.esselunga.it/x/sands-sticker.pdf", titolo="Sand Stickers"))
    # PDF solo immagine: nessun testo, scartato
    monkeypatch.setattr(esselunga, "scarica_testo_pdf", lambda f, url: "")
    with pytest.raises(AvvisoScartato):
        c.elabora(None, Avviso(url="https://www.esselunga.it/x/ananas.pdf", titolo="Ananas"))


# --- Conad ------------------------------------------------------------------

def test_conad_elenco():
    avvisi = conad.avvisi_da_html(leggi("conad.html"))
    assert 6 <= len(avvisi) <= 12
    birra = avvisi[0]
    assert birra.data == "2026-11-06" and birra.titolo.startswith("Birra Castello")
    assert birra.extra["produttore"] is None                     # "cluster 0.33X3" non è un produttore
    pancetta = next(a for a in avvisi if "Pancetta" in a.titolo)
    assert pancetta.extra["produttore"] == "SALUMIFICIO CAMPIDANESE SU SARTIZZU"


def test_conad_titoli():
    assert conad.dividi_titolo("Richiamo Salamella dolce- FRANCHI SALUMI SRL") == ("Salamella dolce", "FRANCHI SALUMI SRL")
    assert conad.dividi_titolo("Richiamo Simmenthal - BOLTON FOOD SPA") == ("Simmenthal", "BOLTON FOOD SPA")
    assert conad.dividi_titolo("Richiamo Birra Castello lager - cluster 0.33X3") == ("Birra Castello lager - cluster 0.33X3", None)


def test_conad_pdf_modello_e_immagine(monkeypatch):
    c = conad.Conad()
    avviso = Avviso(url="https://www.conad.it/assets/x/trippa.pdf", titolo="Simmenthal", data="2026-10-02", extra={"produttore": "BOLTON FOOD SPA"})
    monkeypatch.setattr(conad, "scarica_testo_pdf", lambda f, url: leggi("trippa.txt"))
    r = c.elabora(None, avviso)
    assert r["dettagli"]["lotti"] == ["K155", "K175", "K176"]    # lotti separati per il controllo con la fotocamera
    assert r["data_pubblicazione"] == "2026-10-02"               # data di pubblicazione di Conad, non del modello
    assert r["marca"] == "SIMMENTHAL" and r["denominazione"] == "Trippa preparata con sugo"
    assert r["dettagli"]["scadenza"] == "30-06-2029" and r["categoria_rischio"] == "allergeni"
    # PDF immagine: si usano i dati della scheda, senza inventare lotti
    monkeypatch.setattr(conad, "scarica_testo_pdf", lambda f, url: "")
    r = c.elabora(None, avviso)
    assert r["denominazione"] == "Simmenthal" and r["marca"] == "BOLTON FOOD SPA" and not r["dettagli"]


# --- Carrefour --------------------------------------------------------------

def test_carrefour_elenco_e_data_dal_file():
    avvisi = carrefour.avvisi_da_html(leggi("carrefour.html"))
    assert len(avvisi) == 1
    a = avvisi[0]
    assert a.titolo == "Cornetto Veganok Vuoto" and a.data == "2026-06-27"


def test_carrefour_non_alimentare(monkeypatch):
    c = carrefour.Carrefour()
    with pytest.raises(AvvisoScartato):
        c.elabora(None, Avviso(url="https://www.carrefour.it/x/aspirapolvere_1782543048513.pdf", titolo="Aspirapolvere senza fili", data="2026-11-01"))


# --- regole comuni ----------------------------------------------------------

def test_modello_data_marchio_lotti():
    campi = comuni.leggi_modello(leggi("fichi.txt"))
    assert campi["data_modello"] == "2026-07-28" and campi["marchio_prodotto"] == "NOBERASCO SPA"
    assert campi["lotti"] == ["L6075A"]


def test_eta_massima():
    assert comuni.troppo_vecchio("2026-06-01", oggi=date(2026, 11, 13))
    assert not comuni.troppo_vecchio("2026-10-01", oggi=date(2026, 11, 13))
    assert not comuni.troppo_vecchio(None)


def test_scartati_ricordati(tmp_path, monkeypatch):
    import scraper.main as m

    class Vecchia(esselunga.Esselunga):
        def scopri(self, fetcher):
            return [Avviso(url="https://www.esselunga.it/x/vecchio.pdf", titolo="Vecchio", data="2025-01-01")]
        def elabora(self, fetcher, avviso):
            raise AssertionError("un avviso troppo vecchio non va nemmeno scaricato")

    monkeypatch.setattr(m.connettori, "attivi", lambda: [Vecchia()])
    store = Store(tmp_path / "data")
    nuovi = []
    m.esegui_connettori(None, store, nuovi)
    assert nuovi == [] and store.scartato("esselunga", "esselunga-vecchio")
    m.esegui_connettori(None, store, nuovi)                       # la seconda volta non viene riconsiderato


def test_secondo_modello_di_cartello():
    campi = comuni.leggi_modello(leggi("birra.txt"))
    assert campi["lotti"] == ["PL2116"] and campi["data_modello"] == "2026-11-02"


def test_classificazione_testi_liberi():
    assert comuni.classifica_rischio("Valori di Ocratossina A oltre i limiti di legge") == "chimico"
    assert comuni.classifica_rischio("Problema fisico di confezionamento.") == "fisico"
    assert comuni.classifica_rischio("Possibile presenza di Listeria monocytogenes") == "microbiologico"
    assert comuni.classifica_rischio("Presenza di sedano non dichiarato in etichetta") == "allergeni"
    assert comuni.classifica_rischio("Latte parzialmente scremato") == "altro"       # nome del prodotto, non un rischio
    assert comuni.classifica_rischio("Errata indicazione in etichetta del TMC") == "altro"


def test_avvisi_senza_data(tmp_path, monkeypatch):
    """Esselunga non indica le date: i cartelli già presenti all'attivazione sono vecchi,
    quelli comparsi dopo prendono la data del giorno in cui compaiono."""
    import scraper.main as m
    elenco = [Avviso(url="https://www.esselunga.it/x/cartello_veggarella.pdf", titolo="Veggarella", extra={"prodotti": ["Veggarella"]})]

    class Finta(esselunga.Esselunga):
        def scopri(self, fetcher):
            return list(elenco)

    monkeypatch.setattr(esselunga, "scarica_testo_pdf", lambda f, url: leggi("veggarella.txt"))
    monkeypatch.setattr(m.connettori, "attivi", lambda: [Finta()])
    store = Store(tmp_path / "data")
    nuovi = []
    m.esegui_connettori(None, store, nuovi)                       # prima esecuzione: la Veggarella c'era già
    assert nuovi == [] and store.scartato("esselunga", "esselunga-cartello-veggarella")
    elenco.insert(0, Avviso(url="https://www.esselunga.it/x/cartello_veggarella_2.pdf", titolo="Veggarella 2", extra={"prodotti": ["Veggarella"]}))
    m.esegui_connettori(None, store, nuovi)                       # nuovo cartello senza data: data di oggi
    assert nuovi == ["esselunga-cartello-veggarella-2"]
    r = store.items["esselunga-cartello-veggarella-2"]
    assert r["data_pubblicazione"] == date.today().isoformat() and r["data_stimata"] is True


# --- Iper La grande i -------------------------------------------------------

def test_iper_elenco():
    avvisi = iper.avvisi_da_html(leggi("iper.html"))
    assert len(avvisi) == 14
    assert all(a.url.startswith("https://www.iper.it/assets/") and a.url.endswith(".pdf") for a in avvisi)
    fiore = avvisi[0]
    assert fiore.titolo == "FIORE SARDO DOP" and fiore.extra["produttore"] == "CASEIFICIO SIAS"
    assert fiore.extra["motivo"] == "presenza di Listeria monocytogenes"
    pepe = next(a for a in avvisi if "PEPE" in a.titolo)          # solo "PRODOTTO - motivo"
    assert pepe.extra["produttore"] is None and "AFLATOSSINA" in pepe.extra["motivo"]


def test_iper_modello_immagine_e_non_alimentari(monkeypatch):
    c = iper.Iper()
    avvisi = {a.titolo: a for a in iper.avvisi_da_html(leggi("iper.html"))}
    monkeypatch.setattr(iper, "scarica_testo_pdf", lambda f, url: leggi("iper-roccaverano.txt"))
    r = c.elabora(None, avvisi["ROCCAVERANO DOP"])
    assert r["id"].startswith("iper-") and r["fonti"] == ["iper"] and r["fonte"] == "Iper La grande i"
    assert r["data_pubblicazione"] == "2026-09-23" and r["marca"] == "AGRILANGA"
    assert r["categoria_rischio"] == "microbiologico" and r["pdf_url"].endswith(".pdf")
    # PDF solo immagine: restano i dati del riquadro, senza lotti
    monkeypatch.setattr(iper, "scarica_testo_pdf", lambda f, url: "")
    r = c.elabora(None, avvisi["FIORE SARDO DOP"])
    assert r["denominazione"] == "FIORE SARDO DOP" and r["marca"] == "CASEIFICIO SIAS"
    assert r["categoria_rischio"] == "microbiologico" and not r["dettagli"]
    # il giocattolo con amianto non è un alimento
    with pytest.raises(AvvisoScartato):
        c.elabora(None, avvisi["PERSONAGGI STRETCH SQUAD XXL"])


# --- Unes ---------------------------------------------------------------------

def test_unes_elenco_e_modello(monkeypatch):
    avvisi = unes.avvisi_da_html(leggi("unes.html"))
    assert [a.titolo for a in avvisi] == ["NUTELLA CROISSANT T4", "NUTELLA MUFFIN T1x8"]   # niente PDF sugli imballaggi
    croissant = avvisi[0]
    assert croissant.data == "2026-06-25" and croissant.extra["ean"] == "8000500413654"
    monkeypatch.setattr(unes, "scarica_testo_pdf", lambda f, url: leggi("unes-croissant.txt"))
    r = unes.Unes().elabora(None, croissant)
    assert r["fonti"] == ["unes"] and r["categoria_rischio"] == "fisico"
    assert r["dettagli"]["ean"] == "8000500413654"
    assert not r["dettagli"].get("lotti") and not r["dettagli"].get("scadenza")   # "Vedi Immagine 2" non è un lotto


# --- Todis --------------------------------------------------------------------

def test_todis_elenco_e_modello(monkeypatch):
    avvisi = todis.avvisi_da_html(leggi("todis.html"))
    assert len(avvisi) == 3                                       # l'avviso sulle etichette dell'olio non è un richiamo
    uva = avvisi[0]
    assert uva.titolo == "Uva Sultanina 250 gr Solo Sano" and "?" not in uva.url
    assert uva.extra["motivo"].startswith("possibile presenza di ocratossina")
    monkeypatch.setattr(todis, "scarica_testo_pdf", lambda f, url: leggi("todis-uva.txt"))
    r = todis.Todis().elabora(None, uva)
    assert r["data_pubblicazione"] == "2026-05-14" and r["dettagli"]["lotti"] == ["25365-26012"]
    assert r["marca"] == "SOLO SANO" and r["categoria_rischio"] == "chimico"
    # PDF immagine: titolo e motivo del paragrafo, senza lotti
    monkeypatch.setattr(todis, "scarica_testo_pdf", lambda f, url: "")
    r = todis.Todis().elabora(None, avvisi[2])
    assert r["denominazione"].startswith("Caffè macinato 100% Arabica") and r["categoria_rischio"] == "chimico"
    assert not r["dettagli"]
