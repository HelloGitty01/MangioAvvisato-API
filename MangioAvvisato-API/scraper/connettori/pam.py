"""Connettore Pam Panorama.

Elenco: https://www.pampanorama.it/richiami
Ogni richiamo è una scheda (.CallBackSectionCardWrapper) con data ("31/8/2026"),
titolo e link alla pagina del richiamo (/richiami/<slug>). La pagina contiene un
testo ("Il motivo del richiamo è dovuto a ...") e quasi sempre un PDF sul
modello ministeriale, ospitato su Amazon S3. Se il PDF manca o è un'immagine,
si importano titolo, data e motivo della pagina, senza lotti.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..parse import parse_italian_date
from . import comuni
from .base import Avviso, Connettore
from .comuni import (AvvisoScartato, classifica_rischio, e_modello_di_richiamo, leggi_modello, motivo_breve,
                     record_da_modello, scarica_testo_pdf, sembra_alimentare)

SITO = "https://www.pampanorama.it/"
PAGINA = "https://www.pampanorama.it/richiami"


def avvisi_da_html(html: str, base: str = SITO) -> list[Avviso]:
    soup = BeautifulSoup(html, "html.parser")
    avvisi: dict[str, Avviso] = {}
    for scheda in soup.select(".CallBackSectionCardWrapper"):
        link = scheda.find("a", href=True)
        titolo = scheda.select_one(".CallBackSectionCardTitle")
        if not link or not titolo or "/richiami/" not in link["href"]:
            continue
        data = scheda.select_one(".CallBackSectionCardDate")
        url = urljoin(base, link["href"])
        avvisi.setdefault(url, Avviso(
            url=url, titolo=" ".join(titolo.get_text(" ", strip=True).split()),
            data=parse_italian_date(data.get_text(" ", strip=True)) if data else None,
        ))
    return list(avvisi.values())


def leggi_dettaglio(html: str, base: str = SITO) -> tuple[str | None, str]:
    """PDF del richiamo (se c'è) e testo della pagina."""
    soup = BeautifulSoup(html, "html.parser")
    for x in soup.find_all(["script", "style", "svg", "header", "footer", "nav"]):
        x.decompose()
    pdf = next((urljoin(base, a["href"]) for a in soup.find_all("a", href=True) if ".pdf" in a["href"].lower()), None)
    h1 = soup.find("h1")
    contenitore = h1.find_parent(["article", "section", "main"]) if h1 else None
    testo = (contenitore or soup.body or soup).get_text(" ", strip=True)
    return pdf, " ".join(testo.split())


def motivo_da_testo(testo: str) -> str | None:
    m = re.search(r"motivo del richiamo è(?: dovuto)?(?: a| alla| al)?\s+(.+?)\.(?:\s|$)", testo, re.I)
    return m.group(1).strip() if m else None


class Pam(Connettore):
    id = "pam"
    nome = "Pam Panorama"
    sito = SITO
    pagine_note = (PAGINA,)
    attivo = False   # da accendere dopo un giro di prova

    def scopri(self, fetcher) -> list[Avviso]:
        return avvisi_da_html(fetcher.get(PAGINA).text)

    def elabora(self, fetcher, avviso: Avviso) -> dict:
        if not sembra_alimentare(avviso.titolo):
            raise AvvisoScartato("prodotto non alimentare")
        pdf, testo_pagina = leggi_dettaglio(fetcher.get(avviso.url).text)
        motivo = motivo_da_testo(testo_pagina)
        if pdf:
            testo = scarica_testo_pdf(fetcher, pdf)
            # il ciclo principale cerca il PDF sotto l'indirizzo dell'avviso (per le foto)
            comuni.PDF_SCARICATI[avviso.url] = comuni.PDF_SCARICATI.get(pdf, b"")
            if e_modello_di_richiamo(testo):
                record = record_da_modello(self, avviso, leggi_modello(testo), motivo=motivo_breve(motivo))
                record["pdf_url"] = pdf
                return record
        return self.record_base(
            avviso, denominazione=avviso.titolo, motivo=motivo_breve(motivo),
            categoria_rischio=classifica_rischio(motivo, avviso.titolo), pdf_url=pdf,
        )
