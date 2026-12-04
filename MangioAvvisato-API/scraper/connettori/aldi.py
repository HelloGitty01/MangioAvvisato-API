"""Connettore Aldi.

Pagina: https://www.aldi.it/servizi-aldi/richiamo-prodotto
Mostra solo i richiami in corso, ciascuno come riquadro con foto e link "Scopri
di più" a un comunicato ospitato sul CMS di Aldi, senza estensione nel nome
("Comunicato sito web Richiamo 541074 - Mozzarella grattugiata 250g"). Il nome
del prodotto si ricava dall'indirizzo del comunicato. Aldi richiama spesso anche
prodotti non alimentari (scarpe, attrezzi): per legge i richiami alimentari usano
il modello ministeriale, quindi un comunicato leggibile ma senza modello si scarta.
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urljoin

from bs4 import BeautifulSoup

from .base import Avviso, Connettore
from .comuni import (AvvisoScartato, classifica_rischio, e_modello_di_richiamo, leggi_modello, record_da_modello,
                     scarica_testo_pdf, sembra_alimentare)

SITO = "https://www.aldi.it/"
PAGINA = "https://www.aldi.it/servizi-aldi/richiamo-prodotto"


def prodotto_da_url(url: str) -> str:
    """".../Comunicato%20sito%20web%20Richiamo%20541074%20-%20Mozzarella%20grattugiata%20250g" -> "Mozzarella grattugiata 250g"."""
    nome = unquote(url.rstrip("/").split("/")[-1].split("?")[0])
    nome = re.sub(r"\.pdf$", "", nome, flags=re.I)
    m = re.search(r"richiamo\s*\d*\s*[-–]\s*(.+)$", nome, re.I)
    return " ".join((m.group(1) if m else nome).split())


def avvisi_da_html(html: str, base: str = SITO) -> list[Avviso]:
    soup = BeautifulSoup(html, "html.parser")
    avvisi: dict[str, Avviso] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "richiamo" not in unquote(href).lower() or "/servizi" in href or a.find_parent(class_=re.compile("notification-banner")):
            continue
        if a.get("data-track-type") != "download" and ".pdf" not in href.lower():
            continue
        url = urljoin(base, href)
        avvisi.setdefault(url, Avviso(url=url, titolo=prodotto_da_url(url)))
    return list(avvisi.values())


class Aldi(Connettore):
    id = "aldi"
    nome = "Aldi"
    sito = SITO
    pagine_note = (PAGINA,)
    attivo = False   # da accendere dopo un giro di prova: il formato dei comunicati è da verificare

    def scopri(self, fetcher) -> list[Avviso]:
        return avvisi_da_html(fetcher.get(PAGINA).text)

    def elabora(self, fetcher, avviso: Avviso) -> dict:
        if not sembra_alimentare(avviso.titolo):
            raise AvvisoScartato("prodotto non alimentare")
        testo = scarica_testo_pdf(fetcher, avviso.url)
        if e_modello_di_richiamo(testo):
            record = record_da_modello(self, avviso, leggi_modello(testo))
            record["pdf_url"] = avviso.url
            return record
        if testo.strip():
            raise AvvisoScartato("comunicato senza modello di richiamo alimentare")
        return self.record_base(avviso, denominazione=avviso.titolo,
                                categoria_rischio=classifica_rischio(avviso.titolo), pdf_url=avviso.url)
