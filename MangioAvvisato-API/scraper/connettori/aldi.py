"""Connettore Aldi.

Pagina: https://www.aldi.it/servizi-aldi/richiamo-prodotto
Mostra solo i richiami in corso, ciascuno come riquadro con foto e link "Scopri
di più" a un comunicato ospitato sul CMS di Aldi, senza estensione nel nome
("Comunicato sito web Richiamo 541074 - Mozzarella grattugiata 250g"). Il nome
del prodotto si ricava dall'indirizzo del comunicato. Aldi richiama spesso anche
prodotti non alimentari (scarpe, attrezzi): i comunicati sono spesso in testo
libero, quindi alimento o no si decide con la regola comune (comuni.py).
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urljoin

from bs4 import BeautifulSoup

from .base import Avviso, Connettore
from .comuni import (classifica_rischio, e_modello_di_richiamo, leggi_modello, motivo_breve, motivo_da_testo_libero,
                     record_da_modello, record_senza_modello, scarica_testo_pdf)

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
    puo_essere_vuoto = True   # mostra solo i richiami in corso
    attivo = False   # da accendere dopo un giro di prova: il formato dei comunicati è da verificare

    def scopri(self, fetcher) -> list[Avviso]:
        return avvisi_da_html(fetcher.get(PAGINA).text)

    def elabora(self, fetcher, avviso: Avviso) -> dict:
        testo = scarica_testo_pdf(fetcher, avviso.url)
        if e_modello_di_richiamo(testo):
            record = record_da_modello(self, avviso, leggi_modello(testo))
            record["pdf_url"] = avviso.url
            return record
        # comunicato in testo libero: alimento o no si decide dal nome (regola comune)
        motivo = motivo_da_testo_libero(testo)
        return record_senza_modello(
            self, avviso, denominazione=avviso.titolo, motivo=motivo_breve(motivo),
            categoria_rischio=classifica_rischio(motivo, testo, avviso.titolo), pdf_url=avviso.url,
            dettagli={"motivo_esteso": motivo} if motivo else {},
        )
