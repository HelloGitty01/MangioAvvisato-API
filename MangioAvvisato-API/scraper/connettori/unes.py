"""Connettore Unes (anche U2 Supermercato).

Elenco: https://www.unes.it/it/allerte-alimentari
Ogni avviso è un blocco .generic-block-component con il nome del prodotto (h2),
l'EAN nella descrizione e il link "Scarica" al PDF, che è il modello di richiamo
ministeriale (spesso con la data nel nome del file). Nella stessa pagina ci sono
altri blocchi con PDF che non sono richiami (smaltimento imballaggi): si tengono
solo quelli con un EAN o con "richiam" nel nome del file.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import Avviso, Connettore
from .comuni import (AvvisoScartato, classifica_rischio, e_modello_di_richiamo, leggi_modello, record_da_modello,
                     scarica_testo_pdf, sembra_alimentare)

PAGINA = "https://www.unes.it/it/allerte-alimentari"


def data_da_nome_file(url: str) -> str | None:
    """"mod-richiamo-nutella-croissant-t4-25-06-2026.pdf" -> "2026-06-25"."""
    m = re.search(r"(\d{2})-(\d{2})-(20\d{2})\.pdf", url, re.I)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def avvisi_da_html(html: str, base: str = PAGINA) -> list[Avviso]:
    soup = BeautifulSoup(html, "html.parser")
    avvisi: dict[str, Avviso] = {}
    for blocco in soup.select(".generic-block-component"):
        titolo = blocco.select_one(".generic-block-title")
        link = next((a for a in blocco.select("a[href]") if ".pdf" in a["href"].lower()), None)
        if not titolo or not link:
            continue
        descrizione = blocco.select_one(".generic-block-description")
        testo = " ".join(descrizione.get_text(" ", strip=True).split()) if descrizione else ""
        ean = re.search(r"EAN\s*:?\s*(\d{8,14})", testo, re.I)
        url = urljoin(base, link["href"])
        if not ean and "richiam" not in url.lower():
            continue
        avvisi.setdefault(url, Avviso(
            url=url, titolo=" ".join(titolo.get_text(" ", strip=True).split()),
            data=data_da_nome_file(url), extra={"ean": ean.group(1) if ean else None},
        ))
    return list(avvisi.values())


class Unes(Connettore):
    id = "unes"
    nome = "Unes"
    sito = "https://www.unes.it/"
    pagine_note = (PAGINA,)
    attivo = False   # da accendere dopo un giro di prova

    def scopri(self, fetcher) -> list[Avviso]:
        return avvisi_da_html(fetcher.get(PAGINA).text)

    def elabora(self, fetcher, avviso: Avviso) -> dict:
        if not sembra_alimentare(avviso.titolo):
            raise AvvisoScartato("prodotto non alimentare")
        testo = scarica_testo_pdf(fetcher, avviso.url)
        ean = avviso.extra.get("ean")
        if e_modello_di_richiamo(testo):
            campi = leggi_modello(testo)
            if ean:
                campi["ean"] = ean
            return record_da_modello(self, avviso, campi)
        # PDF solo immagine: restano nome ed EAN del blocco
        return self.record_base(
            avviso, denominazione=avviso.titolo, categoria_rischio=classifica_rischio(avviso.titolo),
            pdf_url=avviso.url, dettagli={"ean": ean} if ean else {},
        )
