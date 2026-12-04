"""Connettore Iper La grande i.

Elenco: https://www.iper.it/richiami-prodotto/
Ogni avviso è un riquadro [data-fragment-grid-download] con una riga di testo
("PRODUTTORE - PRODOTTO - motivo", a volte solo "PRODOTTO - motivo") e il link
al PDF. La pagina non ha date: la data si legge nel PDF, che è quasi sempre il
modello di richiamo ministeriale. Quando il PDF è solo un'immagine, l'avviso si
importa con i dati del riquadro (senza lotti). Nello stesso elenco compaiono
anche giocattoli e altri prodotti non alimentari, che si scartano.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import Avviso, Connettore
from .comuni import (AvvisoScartato, classifica_rischio, e_modello_di_richiamo, leggi_modello, record_da_modello,
                     scarica_testo_pdf, sembra_alimentare)

PAGINA = "https://www.iper.it/richiami-prodotto/"

# Parole che nei riquadri di Iper indicano un prodotto non alimentare.
NON_ALIMENTARI_IPER = re.compile(r"\btoys?\b|amianto|imbottitur|personagg", re.I)


def dividi_riga(riga: str) -> tuple[str, str | None, str | None]:
    """"CASEIFICIO SIAS - FIORE SARDO DOP - presenza di Listeria" -> (prodotto, produttore, motivo)."""
    parti = [p.strip() for p in re.split(r"\s+[-–]\s+", riga) if p.strip()]
    if len(parti) >= 3:
        return " - ".join(parti[1:-1]), parti[0], parti[-1]
    if len(parti) == 2:
        return parti[0], None, parti[1]
    return riga.strip(), None, None


def avvisi_da_html(html: str, base: str = PAGINA) -> list[Avviso]:
    soup = BeautifulSoup(html, "html.parser")
    avvisi: dict[str, Avviso] = {}
    for riquadro in soup.select("[data-fragment-grid-download]"):
        link = next((a for a in riquadro.select("a[href]") if ".pdf" in a["href"].lower()), None)
        testo = riquadro.select_one("[data-searchable-content]")
        if not link or not testo:
            continue
        riga = " ".join(testo.get_text(" ", strip=True).split())
        prodotto, produttore, motivo = dividi_riga(riga)
        url = urljoin(base, link["href"])
        avvisi.setdefault(url, Avviso(url=url, titolo=prodotto,
                                      extra={"produttore": produttore, "motivo": motivo, "riga": riga}))
    return list(avvisi.values())


class Iper(Connettore):
    id = "iper"
    nome = "Iper La grande i"
    sito = "https://www.iper.it/"
    pagine_note = (PAGINA,)
    attivo = False   # da accendere dopo un giro di prova

    def scopri(self, fetcher) -> list[Avviso]:
        return avvisi_da_html(fetcher.get(PAGINA).text)

    def elabora(self, fetcher, avviso: Avviso) -> dict:
        riga = avviso.extra.get("riga", avviso.titolo)
        if not sembra_alimentare(riga) or NON_ALIMENTARI_IPER.search(riga):
            raise AvvisoScartato("prodotto non alimentare")
        produttore = avviso.extra.get("produttore")
        motivo = avviso.extra.get("motivo")
        testo = scarica_testo_pdf(fetcher, avviso.url)
        if e_modello_di_richiamo(testo):
            return record_da_modello(self, avviso, leggi_modello(testo), marca=produttore, motivo=motivo)
        # PDF solo immagine: i dati sicuri sono quelli del riquadro
        return self.record_base(
            avviso, denominazione=avviso.titolo, marca=produttore, motivo=motivo,
            categoria_rischio=classifica_rischio(motivo, avviso.titolo), pdf_url=avviso.url,
        )
