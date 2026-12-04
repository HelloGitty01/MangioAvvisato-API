"""Connettore Penny.

Pagina: https://www.penny.it/controllo-qualita/richiamo-prodotti
La pagina mostra solo i richiami in corso, ciascuno in una sezione con i nomi dei
prodotti, scadenza, lotto, produttore, il link "Clicca qui per i dettagli" al PDF
(modello ministeriale) e l'elenco delle regioni coinvolte, che si conserva nei
dettagli. Il CMS a volte ripete la stessa sezione: si tiene un avviso per PDF.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import Avviso, Connettore
from .comuni import (AvvisoScartato, classifica_rischio, e_modello_di_richiamo, leggi_modello, record_da_modello,
                     scarica_testo_pdf, sembra_alimentare)

PAGINA = "https://www.penny.it/controllo-qualita/richiamo-prodotti"


def _e_documento(href: str) -> bool:
    h = href.lower()
    return ".pdf" in h or "kc-usercontent.com" in h


def avvisi_da_html(html: str, base: str = PAGINA) -> list[Avviso]:
    soup = BeautifulSoup(html, "html.parser")
    for x in soup.find_all(["script", "style", "svg"]):
        x.decompose()
    avvisi: dict[str, Avviso] = {}
    for sezione in soup.select("section"):
        link = next((a for a in sezione.select("a[href]") if _e_documento(a["href"])), None)
        if not link:
            continue
        righe = [" ".join(t.split()) for t in sezione.get_text("\n", strip=True).split("\n")]
        righe = [r for r in righe if r and r != ":"]
        if not any(re.match(r"lotto", r, re.I) for r in righe):
            continue
        fine = next((i for i, r in enumerate(righe) if re.match(r"data di scadenza|lotto|nome del produttore", r, re.I)), 0)
        prodotti = list(dict.fromkeys(righe[:fine]))
        inizio_regioni = next((i for i, r in enumerate(righe) if re.search(r"seguenti regioni", r, re.I)), None)
        regioni = righe[inizio_regioni + 1:] if inizio_regioni is not None else []
        url = urljoin(base, link["href"])
        avvisi.setdefault(url, Avviso(url=url, titolo=" · ".join(prodotti),
                                      extra={"prodotti": prodotti, "regioni": regioni}))
    return list(avvisi.values())


class Penny(Connettore):
    id = "penny"
    nome = "Penny"
    sito = "https://www.penny.it/"
    pagine_note = (PAGINA,)
    attivo = False   # da accendere dopo un giro di prova

    def scopri(self, fetcher) -> list[Avviso]:
        return avvisi_da_html(fetcher.get(PAGINA).text)

    def elabora(self, fetcher, avviso: Avviso) -> dict:
        if not sembra_alimentare(avviso.titolo):
            raise AvvisoScartato("prodotto non alimentare")
        regioni = avviso.extra.get("regioni") or []
        testo = scarica_testo_pdf(fetcher, avviso.url)
        if e_modello_di_richiamo(testo):
            campi = leggi_modello(testo)
            if regioni:
                campi["regioni"] = regioni
            return record_da_modello(self, avviso, campi)
        return self.record_base(
            avviso, denominazione=avviso.titolo, categoria_rischio=classifica_rischio(avviso.titolo),
            pdf_url=avviso.url, dettagli={"regioni": regioni} if regioni else {},
        )
