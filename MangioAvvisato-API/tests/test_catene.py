"""Connettori delle catene, provati sulle pagine e sui PDF reali raccolti dalla ricognizione."""

import json
import types
from datetime import date
from pathlib import Path

import pytest

from scraper.connettori import aldi, carrefour, comuni, conad, esselunga, ins, iper, pam, penny, selex, todis, unes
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
    # adesivi con sabbia: niente modello, nome di una categoria che il Ministero non tratta
    monkeypatch.setattr(esselunga, "scarica_testo_pdf", lambda f, url: leggi("sands-sticker.txt"))
    with pytest.raises(AvvisoScartato):
        c.elabora(None, Avviso(url="https://www.esselunga.it/x/sands-sticker.pdf", titolo="Adesivi con sabbia", extra={"prodotti": ["Adesivi con sabbia"]}))
    # cartello solo immagine di un alimento: entra con il nome del riquadro
    monkeypatch.setattr(esselunga, "scarica_testo_pdf", lambda f, url: "")
    r = c.elabora(None, Avviso(url="https://www.esselunga.it/x/ananas.pdf", titolo="Ananas a fette 250g", extra={"prodotti": ["Ananas a fette 250g"]}))
    assert r["denominazione"] == "Ananas a fette 250g" and "_da_verificare" not in r
    # nome che non dice niente: si importa solo se il Ministero lo ha già pubblicato
    r = c.elabora(None, Avviso(url="https://www.esselunga.it/x/calmo.pdf", titolo="Calmo Still", extra={"prodotti": ["Calmo Still"]}))
    assert r["_da_verificare"]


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
    monkeypatch.setattr(carrefour, "scarica_testo_pdf", lambda f, url: "")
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


# --- Penny --------------------------------------------------------------------

def test_penny_sezione_con_regioni(monkeypatch):
    avvisi = penny.avvisi_da_html(leggi("penny.html"))
    assert len(avvisi) == 1                                       # la sezione ripetuta dal CMS conta una volta
    salame = avvisi[0]
    assert salame.extra["prodotti"] == ["SALAME MAGRO WELLESS 100g", "SALAME MAGRO 100g"]
    assert "Toscana" in salame.extra["regioni"] and len(salame.extra["regioni"]) == 12
    monkeypatch.setattr(penny, "scarica_testo_pdf", lambda f, url: leggi("penny-salame.txt"))
    r = penny.Penny().elabora(None, salame)
    assert r["data_pubblicazione"] == "2026-11-19" and r["marca"] == "WELLESS"
    assert r["categoria_rischio"] == "microbiologico" and r["dettagli"]["regioni"][0] == "Toscana"
    assert r["titolo"] == "SALAME MAGRO WELLESS 100g · SALAME MAGRO 100g"


# --- Pam Panorama -------------------------------------------------------------

def test_pam_elenco_e_scheda(monkeypatch):
    avvisi = pam.avvisi_da_html(leggi("pam.html"))
    assert len(avvisi) == 20 and avvisi[0].data == "2026-08-31"
    hummus = next(a for a in avvisi if a.url.endswith("/richiami/hummus-zorbas"))
    assert hummus.data == "2026-07-06" and hummus.titolo == "Hummus salsa a base di ceci Zorbas"

    class Pagina:
        text = leggi("pam-hummus.html")
    fetcher = types.SimpleNamespace(get=lambda url, **k: Pagina())
    monkeypatch.setattr(pam, "scarica_testo_pdf", lambda f, url: leggi("pam-hummus.txt"))
    r = pam.Pam().elabora(fetcher, hummus)
    assert r["id"] == "pam-hummus-zorbas" and r["dettagli"]["lotti"] == ["110601"]
    assert r["pdf_url"].startswith("https://it-pampanorama-dev.s3.") and r["categoria_rischio"] == "microbiologico"
    assert r["data_pubblicazione"] == "2026-07-06"                # la data della scheda prevale su quella del modulo


# --- Selex --------------------------------------------------------------------

def test_selex_elenco_e_scheda(monkeypatch):
    avvisi = selex.avvisi_da_html(leggi("selex.html"))
    assert len(avvisi) == 10 and avvisi[0].data == "2026-09-30"
    sugo = avvisi[0]
    campi, pdf = selex.leggi_scheda(leggi("selex-sugo.html"))
    assert campi["lotto"] == "LB187DB01" and campi["prodotto da"].startswith("GUSTIBUS")
    assert "Cartello%20di%20Richiamo" in pdf                     # non il bilancio né il codice etico

    class Pagina:
        text = leggi("selex-sugo.html")
    fetcher = types.SimpleNamespace(get=lambda url, **k: Pagina())
    monkeypatch.setattr(selex, "scarica_testo_pdf", lambda f, url: leggi("selex-sugo.txt"))
    r = selex.Selex().elabora(fetcher, sugo)
    assert r["fonti"] == ["selex"] and r["categoria_rischio"] == "fisico" and r["pdf_url"] == pdf
    # cartello illeggibile: valgono i campi della scheda
    monkeypatch.setattr(selex, "scarica_testo_pdf", lambda f, url: "")
    r = selex.Selex().elabora(fetcher, sugo)
    assert r["dettagli"]["lotti"] == ["LB187DB01"] and r["dettagli"]["scadenza"] == "07/2029"
    assert r["motivo"].startswith("Possibile presenza di frammenti di vetro")


# --- Aldi ---------------------------------------------------------------------

def test_aldi_comunicati(monkeypatch):
    avvisi = aldi.avvisi_da_html(leggi("aldi.html"))
    assert [a.titolo for a in avvisi] == ["Mozzarella grattugiata 250g"]   # il banner non è un secondo avviso
    c = aldi.Aldi()
    # comunicato in testo libero su un alimento: entra, con motivo e rischio letti dal testo
    monkeypatch.setattr(aldi, "scarica_testo_pdf", lambda f, url: "ALDI informa che il prodotto MILSANI Mozzarella grattugiata "
                        "250 g viene richiamato a causa della possibile presenza di Listeria monocytogenes. Riportalo al negozio.")
    r = c.elabora(None, avvisi[0])
    assert r["denominazione"] == "Mozzarella grattugiata 250g" and r["id"].startswith("aldi-")
    assert r["categoria_rischio"] == "microbiologico" and r["motivo"].startswith("possibile presenza di Listeria")
    assert "_da_verificare" not in r
    # scarpe: scartate, anche se il comunicato è leggibile
    monkeypatch.setattr(aldi, "scarica_testo_pdf", lambda f, url: "Richiamo delle scarpe da trekking per difetto della suola")
    with pytest.raises(AvvisoScartato):
        c.elabora(None, Avviso(url="https://dm.emea.cms.aldi.cx/x/Richiamo%201%20-%20Scarpe%20uomo", titolo="Scarpe uomo"))


# --- iN's Mercato -------------------------------------------------------------

def test_ins_testo_strutturato():
    avvisi = ins.avvisi_da_html(leggi("ins.html"))
    assert len(avvisi) == 3 and len({a.url for a in avvisi}) == 3   # due avvisi sul tonno, distinti dalla data
    barretta = avvisi[0]
    assert barretta.data == "2026-11-23" and barretta.url.endswith("#2026-11-23-protein-bar-23-mango-vita-good")
    r = ins.Ins().elabora(None, barretta)
    assert r["id"] == "ins-2026-11-23-protein-bar-23-mango-vita-good"
    assert r["denominazione"] == "Protein Bar 23% Mango Vita Good" and r["marca"] == "Vita Good"
    assert r["dettagli"]["lotti"] == ["034692"] and r["dettagli"]["scadenza"] == "21/10/2027"
    assert r["dettagli"]["produttore"] == "Nutrend D.S.A.S." and r["categoria_rischio"] == "allergeni"
    tonno = ins.Ins().elabora(None, avvisi[1])
    assert tonno["categoria_rischio"] == "chimico" and "scadenza" not in tonno["dettagli"]   # "tutte le scadenze"


# --- che cosa entra -----------------------------------------------------------

def test_regola_alimentare():
    e = comuni.esito_prodotto
    assert e("BORRACCIA DI PLASTICA 500 ML") == "alimentare"       # materiale a contatto: lo pubblica il Ministero
    assert e("Pentola antiaderente 24 cm") == "alimentare"
    assert e("Mozzarella grattugiata 250g") == e("Fiore Sardo DOP") == "alimentare"
    assert e("HKH00000 SHAKER MAKER- HELLO KITTY") == "non_alimentare"
    assert e("Scarpe uomo 42") == e("Shampoo 250 ml") == e("PERSONAGGI STRETCH SQUAD XXL") == "non_alimentare"
    assert e("APTAMIL + MELLIN") == e("Brie Tour De Marze") == e("Protein Bar 23% Mango") == "alimentare"
    assert e("Articolo 123") == "incerto"



def test_modello_entra_sempre_e_da_verificare(monkeypatch):
    c = conad.Conad()
    # anche con un nome che non dice niente, il modello ministeriale basta
    monkeypatch.setattr(conad, "scarica_testo_pdf", lambda f, url: leggi("fichi.txt"))
    r = c.elabora(None, Avviso(url="https://www.conad.it/x/a.pdf", titolo="Articolo 123", extra={"produttore": None}))
    assert "_da_verificare" not in r and r["dettagli"]["lotti"] == ["L6075A"]
    # senza modello e con un nome muto: da verificare
    monkeypatch.setattr(conad, "scarica_testo_pdf", lambda f, url: "")
    r = c.elabora(None, Avviso(url="https://www.conad.it/x/b.pdf", titolo="Articolo 123", extra={"produttore": None}))
    assert r["_da_verificare"]
    # il giocattolo di Conad: scartato
    with pytest.raises(AvvisoScartato):
        c.elabora(None, Avviso(url="https://www.conad.it/x/c.pdf", titolo="HKH00000 SHAKER MAKER- HELLO KITTY", extra={"produttore": "HELLO KITTY"}))


def test_lotti_abbreviati_e_marchio_vuoto():
    assert comuni.completa_lotti(["V262871-019", "-020", "-021"]) == ["V262871-019", "V262871-020", "V262871-021"]
    campi = comuni.leggi_modello("RICHIAMO\nData: Marchio del prodotto:\nDenominazione di vendita:\nLotto di produzione:\nMotivo del richiamo:\n")
    assert campi["marchio_prodotto"] is None
    assert comuni.classifica_rischio("Enterococchi intestinali oltre i limiti") == "microbiologico"
    assert comuni.classifica_rischio("Possibile presenza di patulina") == "chimico"


def test_documento_non_pdf():
    class Risposta:
        def __init__(self, c): self.content = c
    f = types.SimpleNamespace(get=lambda url, **k: Risposta(b"<html><body><p>Richiamo a causa della possibile presenza di Listeria.</p></body></html>"))
    assert "Listeria" in comuni.scarica_testo_pdf(f, "https://x/comunicato")
    f = types.SimpleNamespace(get=lambda url, **k: Risposta(b"\x89PNG\r\n immagine"))
    assert comuni.scarica_testo_pdf(f, "https://x/foto") == ""
    f = types.SimpleNamespace(get=lambda url, **k: Risposta(b"%PDF-1.4 rotto"))
    assert comuni.scarica_testo_pdf(f, "https://x/rotto.pdf") == ""


# --- fusione con il Ministero ---------------------------------------------------

def test_fusione_data_piu_vicina_e_senza_marca():
    from scraper import fusione
    m1 = {"id": "tonno-1", "fonti": ["ministero"], "denominazione": "FILETTI DI TONNO SURGELAT", "marca": "SELEZIONE PIÙ", "data_pubblicazione": "2026-10-21"}
    m2 = {"id": "tonno-2", "fonti": ["ministero"], "denominazione": "FILETTI DI TONNO SURGELATO", "marca": "SELEZIONE PIÙ", "data_pubblicazione": "2026-11-06"}
    ins = {"id": "ins-tonno", "fonti": ["ins"], "denominazione": "Filetti di Tonno Surgelato Selezione Più", "marca": "Selezione Più",
           "data_pubblicazione": "2026-11-04", "dettagli": {"lotti": ["76504-01-001"]}}
    archivio = {x["id"]: x for x in (m1, m2, ins)}
    assert fusione.trova_corrispondente(ins, archivio)["id"] == "tonno-2"     # due richiami simili: il più vicino
    # senza marca né lotti: nome identico e date vicine bastano; lontane no
    mg = {"id": "galbanetto", "fonti": ["ministero"], "denominazione": "Salame Galbanetto", "marca": "Galbani", "data_pubblicazione": "2026-08-29"}
    pam = {"id": "pam-galbanetto", "fonti": ["pam"], "denominazione": "Salame Galbanetto 230G", "data_pubblicazione": "2026-08-31"}
    assert fusione.trova_corrispondente(pam, {"galbanetto": mg, "pam-galbanetto": pam})["id"] == "galbanetto"
    assert fusione.trova_corrispondente({**pam, "data_pubblicazione": "2026-09-20"}, {"galbanetto": mg}) is None


# --- connettori fermi -----------------------------------------------------------

def test_salute_connettori():
    from datetime import datetime, timezone
    from scraper import salute
    c = lambda i, vuoto=False: types.SimpleNamespace(id=i, nome=i.title(), puo_essere_vuoto=vuoto)  # noqa: E731
    adesso = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    stato = {
        "fonti": {"ok": "2026-12-10T09:00:00+00:00", "vuoto": "2026-12-10T09:00:00+00:00", "penny": "2026-12-10T09:00:00+00:00",
                  "bloccato": "2026-12-08T09:00:00+00:00"},
        "connettori": {
            "ok": {"primo_controllo": "2026-12-01T00:00:00+00:00", "ultimo_numero": 12, "ultimo_con_avvisi": "2026-12-10T09:00:00+00:00"},
            "vuoto": {"primo_controllo": "2026-12-01T00:00:00+00:00", "ultimo_numero": 0, "ultimo_con_avvisi": "2026-12-05T09:00:00+00:00"},
            "penny": {"primo_controllo": "2026-12-01T00:00:00+00:00", "ultimo_numero": 0, "ultimo_con_avvisi": "2026-12-02T09:00:00+00:00"},
            "bloccato": {"primo_controllo": "2026-12-01T00:00:00+00:00", "ultimo_errore": "HTTP 403"},
        },
    }
    trovati = {p["id"]: p["motivo"] for p in salute.problemi(stato, [c("ok"), c("vuoto"), c("penny", True), c("bloccato"), c("nuovo")], adesso)}
    assert set(trovati) == {"vuoto", "bloccato"}                 # Penny vuota è normale; "nuovo" mai eseguito
    assert "HTTP 403" in trovati["bloccato"] and "vuoto da 5 giorni" in trovati["vuoto"]

    # issue: una nuova per "vuoto", nessun doppione per "bloccato", chiusa quella di "ok"
    chiamate = []
    def gh(*a):
        chiamate.append(a)
        if a[:2] == ("issue", "list"):
            return json.dumps([{"number": 7, "title": "Connettore Bloccato fermo [bloccato]"},
                               {"number": 5, "title": "Connettore Ok fermo [ok]"}])
        return ""
    azioni = salute.sincronizza_issue(salute.problemi(stato, [c("vuoto"), c("bloccato")], adesso), gh)
    assert azioni == ["aperta: Connettore Vuoto fermo [vuoto]", "chiusa: #5 [ok]"]
    assert sum(1 for a in chiamate if a[:2] == ("issue", "create")) == 1


def test_ins_forma_libera_e_foto(tmp_path):
    html = """<div class="row elements"><div class="images"><img src="/wp-content/uploads/2026/12/Richiamo-bulgur-e-quinoa.jpeg"></div>
    <div class="text"><p class="date">04.12.2026</p><h3>Bulgur e Quinoa con Verdure Prendi e Gusta</h3>
    <p>Si informano i gentili clienti del richiamo del prodotto <strong>Bulgur e Quinoa con Verdure</strong>, prodotto da
    AB “Kauno Grūdai” presso lo stabilimento di H. and O. Minkovskių str. 63, Kaunas (Lituania), per presenza di residui
    di clorpirifos. Il richiamo riguarda le confezioni da 220 g dei seguenti lotti di produzione: 63527, 63528 e 63816.</p></div></div>"""
    avviso = ins.avvisi_da_html(html)[0]
    assert avviso.extra["foto"] == "https://www.insmercato.it/wp-content/uploads/2026/12/Richiamo-bulgur-e-quinoa.jpeg"
    r = ins.Ins().elabora(None, avviso)
    assert r["categoria_rischio"] == "chimico" and r["motivo"].startswith("presenza di residui di clorpirifos")
    assert r["dettagli"]["lotti"] == ["63527", "63528", "63816"] and r["dettagli"]["peso_volume"] == "220 g"
    assert r["_foto_url"].endswith("Richiamo-bulgur-e-quinoa.jpeg")
    assert comuni.classifica_rischio("Presenza di ossido di etilene") == "chimico"
    # la foto si salva come quelle estratte dai PDF
    from io import BytesIO
    from PIL import Image, ImageDraw
    from scraper import immagini
    img = Image.new("RGB", (900, 600), "white"); ImageDraw.Draw(img).rectangle((100, 100, 700, 500), fill="orange")
    dati = BytesIO(); img.save(dati, "JPEG")
    foto = immagini.salva_foto(dati.getvalue(), r["id"], tmp_path)
    nome = f"{r['id']}_1-{foto[0]['impronta'][:8]}.webp"
    assert foto[0]["file"] == f"immagini/{nome}" and foto[0]["larghezza"] == 640
    assert (tmp_path / nome).exists() and (tmp_path / "mini" / nome).exists()


def test_rilettura_solo_record_della_catena():
    from scraper import main
    v = comuni.VERSIONE_CONNETTORI
    assert main._da_rileggere({"fonti": ["ins"], "versione_parser": 8}, "ins")
    assert not main._da_rileggere({"fonti": ["ins"], "versione_connettore": v}, "ins")
    assert not main._da_rileggere({"fonti": ["ministero", "ins"]}, "ins")       # già unito al Ministero
    assert not main._da_rileggere(None, "ins")


def test_ins_lotti_in_elenco():
    html = """<div class="row elements"><div class="text"><p class="date">04.12.2026</p><h3>Bulgur e Quinoa con Verdure Prendi e Gusta</h3>
    <p>Richiamo del prodotto per presenza di clorpirifos. Il richiamo riguarda le confezioni da 220 g dei seguenti lotti di produzione.</p>
    <ul><li>63527;</li><li>63528;</li><li>63816.</li></ul></div></div>"""
    r = ins.Ins().elabora(None, ins.avvisi_da_html(html)[0])
    assert r["dettagli"]["lotti"] == ["63527", "63528", "63816"]


def test_errore_500_del_ministero_non_blocca_l_esecuzione(tmp_path, monkeypatch):
    import argparse
    import requests
    from scraper import main
    from scraper.store import Store

    def rotto(*a, **k):
        raise requests.HTTPError("HTTP 500 su https://www.salute.gov.it/")
    monkeypatch.setattr(main, "discover", rotto)
    monkeypatch.setattr(main.config, "BLOCK_RETRY_WAIT", 0)
    monkeypatch.setattr(main.connettori, "TUTTI", [], raising=False)

    class F:
        def reset_browser(self):
            pass
    store = Store(tmp_path)
    args = argparse.Namespace(url=None, backfill=False, max_new=5, out_dir=tmp_path)
    codice = main.run(F(), store, args, [])
    assert codice == 3  # nessun controllo riuscito registrato: errore, ma senza eccezioni


def test_modello_con_etichette_a_capo_e_valori_sopra_l_etichetta():
    # Penny, farina di mais: l'etichetta dell'operatore va a capo in mezzo al valore
    # e lotto e peso stanno sulla riga prima della loro etichetta.
    testo = (Path(__file__).parent / "fixtures" / "catene" / "penny-modello-valori-sopra.txt").read_text(encoding="utf-8")
    campi = comuni.leggi_modello(testo)
    assert campi["denominazione_vendita"] == "FARINA DI MAIS"
    assert campi["operatore"].startswith("Lunigiana Alimentare Snc") and "dell'OSA" not in campi["operatore"]
    assert campi["lotti"] == ["0909262"]
    assert campi["scadenza"] == "30/05/2027"
    assert campi["peso_volume"] == "FARINA MAIS MACINATA A PIETRA 1KG."
    assert comuni.classifica_rischio(campi["motivo_esteso"]) == "chimico"


def test_valore_sopra_etichetta_solo_se_certo():
    from scraper.parse import parse_pdf_text
    # l'etichetta del lotto ha il suo valore sotto: niente spostamenti
    campi = parse_pdf_text("Nome o ragione sociale\ndell'OSA a nome del quale il\nPEDON S.P.A.\n"
                           "prodotto è commercializzato:\n19/06/23\nLotto di produzione:\nPEDON\n"
                           "Nome del produttore: X")
    assert campi["lotti"] == ["PEDON"] and campi["operatore"] == "PEDON S.P.A. 19/06/23"
    # un indirizzo non è un lotto
    campi = parse_pdf_text("Nome o ragione sociale\ndell'OSA a nome del quale il\nFERRI SAS\n"
                           "prodotto è commercializzato:\nVia Roma 1, Milano (MI)\nLotto di produzione:\n"
                           "Nome del produttore: X")
    assert "lotti" not in campi


def test_id_unico_per_file_con_nome_generico():
    a = Avviso(url="https://assets.example/aaa/CARTELLO%20RICHIAMO%20PER%20CLIENTI.pdf", titolo="FARINA")
    b = Avviso(url="https://assets.example/bbb/CARTELLO%20RICHIAMO%20PER%20CLIENTI.pdf", titolo="BISCOTTI")
    assert penny.Penny().id_avviso(a) != penny.Penny().id_avviso(b)
    # i nomi che dicono il prodotto non cambiano
    c = Avviso(url="https://assets.example/ccc/131428%20NUOVO%20CARTELLO%20RICHIAMO-SALAME%20MAGRO.pdf", titolo="X")
    assert penny.Penny().id_avviso(c) == "penny-131428-20nuovo-20cartello-20richiamo-salame-20magro"
    # l'avviso già importato con il nome generico tiene il suo id
    storico = Avviso(url="https://assets-eu-01.kc-usercontent.com/d49cd34d-2aa0-0177-a7ec-f52a295434d9/"
                         "568b0af0-e07a-4c5d-9bc4-c11ee58da6cb/CARTELLO%20RICHIAMO%20PER%20CLIENTI.pdf", titolo="X")
    assert penny.Penny().id_avviso(storico) == "penny-cartello-20richiamo-20per-20clienti"


def test_archivio_senza_prodotti_non_alimentari_delle_catene():
    # Un avviso preso solo dal sito di una catena deve essere di un alimento (o di
    # un materiale a contatto): giocattoli ed elettrodomestici non sono richiami
    # del Ministero e finirebbero nelle notifiche.
    from scraper.store import Store
    store = Store(Path(__file__).parent.parent / "data")
    fuori = [k for k, x in store.items.items() if x.get("fonti") and "ministero" not in x["fonti"]
             and comuni.esito_prodotto(x.get("titolo"), x.get("denominazione")) == "non_alimentare"]
    assert fuori == []
    assert comuni.esito_prodotto("Friggitrice ad aria 6l Crf Home Modello Haf6l1750-26") == "non_alimentare"


def test_pam_elenco_nuovo_senza_classi():
    # Da dicembre 2026 l'elenco Pam è raggruppato per anno, con date "21 dicembre 2026".
    html = """<main><h2>2026</h2><ul>
    <li><a href="/richiami/ravioli-borragine"><span>21 dicembre 2026</span><span>Ravioli alla borragine</span></a></li>
    <li><a href="/richiami/sarde-alla-veneziana-1"><time>16 dicembre 2026</time><h3>Sarde alla veneziana</h3></a></li>
    <li><div><p>31/8/2026</p><a href="https://www.pampanorama.it/richiami/salame-galbanetto">Salame Galbanetto 230G</a></div></li>
    </ul><a href="/richiami?page=2">2</a><a href="/richiami/tacchino-tonnato">Tacchino tonnato</a></main>"""
    avvisi = {a.url.rsplit("/", 1)[1]: a for a in pam.avvisi_da_html(html)}
    assert set(avvisi) == {"ravioli-borragine", "sarde-alla-veneziana-1", "salame-galbanetto"}
    assert avvisi["ravioli-borragine"].titolo == "Ravioli alla borragine"
    assert avvisi["ravioli-borragine"].data == "2026-12-21"
    assert avvisi["sarde-alla-veneziana-1"].titolo == "Sarde alla veneziana"
    assert avvisi["salame-galbanetto"].data == "2026-08-31"


def test_pam_scheda_ignora_i_pdf_del_pie_di_pagina():
    html = """<html><body><main><section><h1>Ravioli alla borragine</h1>
    <p>A seguito di segnalazione è stata rilevata la presenza di alcaloidi pirrolizidinici sopra il limite
    nella materia prima borragine. Non consumare il prodotto.</p></section></main>
    <div class="footer"><a href="https://it-pampanorama-dev.s3.eu-west-3.amazonaws.com/pdf/Pam+Panorama+Parte+Generale.pdf">Modello</a>
    <a href="https://it-pampanorama-dev.s3.eu-west-3.amazonaws.com/etc/regolamenti/codice-etico.pdf">Codice etico</a></div></body></html>"""
    pdf, testo = pam.leggi_dettaglio(html)
    assert pdf is None
    assert pam.motivo_da_testo(testo).startswith("presenza di alcaloidi pirrolizidinici")


def test_selex_grafica_nuova():
    html = """<main><h1>Avvisi ai consumatori</h1><p>7 avvisi di richiamo</p>
    <div class="card"><a href="/avvisi-ai-consumatori/ritiro-prodotto-sugo-basilico"><img src="x.jpg"></a>
      <div><span>30/09/2026</span><h2>Sugo pronto al basilico Selex</h2>
      <a href="/avvisi-ai-consumatori/ritiro-prodotto-sugo-basilico">Maggiori informazioni</a></div></div>
    <div class="card"><a href="/avvisi-ai-consumatori/ritiro-prodotto-ghiaccio-cubetti-selex"><img src="y.jpg"></a>
      <div><span>03/06/2026</span><h2>Ghiaccio a cubetti 2 kg Selex</h2>
      <a href="/avvisi-ai-consumatori/ritiro-prodotto-ghiaccio-cubetti-selex">Maggiori informazioni</a></div></div></main>"""
    avvisi = selex.avvisi_da_html(html, base="https://www.prodottiselex.it/")
    assert [(a.titolo, a.data) for a in avvisi] == [
        ("Sugo pronto al basilico Selex", "2026-09-30"), ("Ghiaccio a cubetti 2 kg Selex", "2026-06-03")]
    assert selex.Selex().id_avviso(avvisi[0]) == "selex-ritiro-prodotto-sugo-basilico"
    scheda = """<main><h1>Sugo</h1><ul><li>Peso: 400 g</li><li>Lotto:</li><li>L123</li>
    <li>Motivo del ritiro: possibile presenza di corpi estranei</li></ul></main>"""
    campi, _ = selex.leggi_scheda(scheda)
    assert campi == {"peso": "400 g", "lotto": "L123", "motivo del ritiro": "possibile presenza di corpi estranei"}
