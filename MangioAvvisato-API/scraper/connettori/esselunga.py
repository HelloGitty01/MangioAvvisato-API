"""Connettore Esselunga.

Pagina: https://www.esselunga.it/it-it/servizio-clienti/allerte-e-richiami.html
Ogni avviso è un riquadro (.cmp-teaser) con titolo "Richiamo prodotto/i", il nome
del prodotto e il link al PDF del cartello. La pagina non ha date: la data si legge
dal PDF. Si importano solo gli avvisi il cui PDF è il modello di richiamo alimentare:
così si escludono i prodotti non alimentari (pubblicati nella stessa pagina) e i PDF
che sono solo immagini.

Quando il sito blocca il runner (da dicembre 2026) si può raccogliere la pagina a
mano dal proprio browser: vedi scraper/manuale.py.
"""

from __future__ import annotations

import logging
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .. import manuale
from ..fetch import BlockedError
from .base import Avviso, Connettore
from .comuni import (classifica_rischio, e_modello_di_richiamo, leggi_modello, record_da_modello, record_senza_modello,
                     scarica_testo_pdf)

log = logging.getLogger(__name__)

PAGINA = "https://www.esselunga.it/it-it/servizio-clienti/allerte-e-richiami.html"


def avvisi_da_html(html: str, base: str = PAGINA) -> list[Avviso]:
    soup = BeautifulSoup(html, "html.parser")
    avvisi: dict[str, Avviso] = {}
    for riquadro in soup.select(".cmp-teaser"):
        titolo = riquadro.select_one(".cmp-teaser__title")
        if not titolo or "richiam" not in titolo.get_text(" ", strip=True).lower():
            continue
        link = riquadro.select_one("a[href]")
        if not link or ".pdf" not in link["href"].lower():
            continue
        url = urljoin(base, link["href"])
        descrizione = riquadro.select_one(".cmp-teaser__description")
        nome = " ".join(descrizione.get_text(" ", strip=True).split()) if descrizione else ""
        if url in avvisi:   # più prodotti nello stesso cartello
            avvisi[url].extra["prodotti"].append(nome)
        else:
            avvisi[url] = Avviso(url=url, titolo=nome, extra={"prodotti": [nome]})
    return list(avvisi.values())


class Esselunga(Connettore):
    id = "esselunga"
    nome = "Esselunga"
    sito = "https://www.esselunga.it/"
    pagine_note = (PAGINA,)
    attivo = True

    raccolta = None   # raccolta manuale in uso in questa esecuzione (scraper/manuale.py)

    def scopri(self, fetcher) -> list[Avviso]:
        self.raccolta = None
        try:
            return avvisi_da_html(fetcher.get(PAGINA).text)
        except Exception as exc:
            # Sito bloccato per il runner: si usa la pagina raccolta a mano, se c'è e non è scaduta.
            raccolta = manuale.piu_recente(self.id)
            if raccolta is None:
                raise
            avvisi = avvisi_da_html(raccolta.html)
            if not avvisi:
                raise
            log.info("Esselunga non raggiungibile (%s): uso la raccolta manuale %s del %s (%d avvisi, %d PDF)",
                     str(exc).splitlines()[0], raccolta.file.name, raccolta.creato, len(avvisi), len(raccolta.pdf))
            self.raccolta = raccolta
            return avvisi

    def elabora(self, fetcher, avviso: Avviso) -> dict:
        if self.raccolta is not None:
            if avviso.url not in self.raccolta.pdf:
                # PDF non raccolto (già in archivio quando è stato preso il file): si riprova più avanti
                raise BlockedError(f"PDF non presente nella raccolta manuale: {avviso.url}")
            fetcher = manuale.FetcherConRaccolta(fetcher, self.raccolta)
        testo = scarica_testo_pdf(fetcher, avviso.url)
        prodotti = [p for p in avviso.extra.get("prodotti", []) if p]
        titolo = " · ".join(prodotti) or avviso.titolo
        if e_modello_di_richiamo(testo):
            return record_da_modello(self, avviso, leggi_modello(testo), titolo=titolo or None)
        # cartello solo immagine: si importa con il nome del riquadro, se è un alimento
        return record_senza_modello(
            self, avviso, *prodotti, titolo=titolo, denominazione=titolo,
            categoria_rischio=classifica_rischio(testo, titolo), pdf_url=avviso.url,
        )
