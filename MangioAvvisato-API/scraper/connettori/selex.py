"""Connettore Selex (prodotti a marchio Selex, Consilia, Saper di Sapori, Happy Dì...,
venduti da Famila, A&O, Emisfero, Il Gigante e dalle altre insegne del gruppo).

Elenco: https://www.selexgc.it/it/avvisi-ai-consumatori
Ogni avviso è un riquadro con data ("30/09/2026"), nome del prodotto e link alla
scheda (/avvisi-ai-consumatori/<slug>). La scheda ha i campi in chiaro (Peso,
Lotto, Data di scadenza, Prodotto da, Motivo del ritiro) e il link "Scarica
documento" al cartello di richiamo in PDF. Le classi CSS sono generate dal sito
(con un codice che cambia a ogni pubblicazione): si cercano per la parte stabile.
Da dicembre 2026 il sito si sta spostando su prodottiselex.it con una grafica
nuova: se i riquadri non si trovano si prendono i link alle schede con la data
accanto, e i campi dalle righe "Etichetta: valore" del testo.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..parse import parse_italian_date
from . import comuni
from .base import Avviso, Connettore
from .comuni import (AvvisoScartato, avvisi_da_link, classifica_rischio, e_modello_di_richiamo, leggi_modello, motivo_breve,
                     record_da_modello, scarica_testo_pdf, record_senza_modello)

SITO = "https://www.selexgc.it/"
PAGINA = "https://www.selexgc.it/it/avvisi-ai-consumatori"


_SCHEDA = re.compile(r"/avvisi-ai-consumatori/[^/?#]+/?$")
_CAMPO = re.compile(r"^(peso|lotto|data di scadenza|prodotto da|motivo del ritiro)\s*:\s*(.*)$", re.I)


def avvisi_da_html(html: str, base: str = SITO) -> list[Avviso]:
    soup = BeautifulSoup(html, "html.parser")
    avvisi: dict[str, Avviso] = {}
    for riquadro in soup.select('[class*="box-with-image-component"][class*="__container"]'):
        link = next((a for a in riquadro.find_all("a", href=True) if "avvisi-ai-consumatori/" in a["href"]), None)
        titolo = riquadro.find(["h2", "h3"])
        if not link or not titolo:
            continue
        data = riquadro.select_one('[class*="postilla"]')
        url = urljoin(base, link["href"])
        avvisi.setdefault(url, Avviso(
            url=url, titolo=" ".join(titolo.get_text(" ", strip=True).split()),
            data=parse_italian_date(data.get_text(" ", strip=True)) if data else None,
        ))
    if avvisi:
        return list(avvisi.values())
    # grafica nuova (dicembre 2026, anche su prodottiselex.it): link alle schede con la data accanto
    return avvisi_da_link(soup, base, _SCHEDA)


def leggi_scheda(html: str, base: str = SITO) -> tuple[dict, str | None]:
    """Campi della scheda ({"lotto": ..., "prodotto da": ...}) e indirizzo del cartello in PDF."""
    soup = BeautifulSoup(html, "html.parser")
    campi: dict[str, str] = {}
    for riga in soup.select('[class*="descriptionContainer"]'):
        parti = [" ".join(x.get_text(" ", strip=True).split()) for x in riga.find_all("span", recursive=False)]
        if len(parti) >= 2 and parti[0].endswith(":"):
            campi[parti[0].rstrip(":").strip().lower()] = parti[1]
    if not campi:   # grafica nuova: righe "Lotto: 12345" nel testo della scheda
        for x in soup.find_all(["script", "style", "header", "footer", "nav"]):
            x.decompose()
        righe = [" ".join(r.split()) for r in soup.get_text("\n").splitlines()]
        righe = [r for r in righe if r]
        for i, r in enumerate(righe):
            m = _CAMPO.match(r)
            if not m:
                continue
            valore = m.group(2).strip() or (righe[i + 1] if i + 1 < len(righe) and not _CAMPO.match(righe[i + 1]) else "")
            if valore:
                campi.setdefault(m.group(1).lower(), valore)
    pdf = next((urljoin(base, a["href"]) for a in soup.find_all("a", href=True)
                if ".pdf" in a["href"].lower() and re.search(r"scarica documento|richiam|ritir", a.get_text(" ", strip=True) + a["href"], re.I)),
               None)
    return campi, pdf


class Selex(Connettore):
    id = "selex"
    nome = "Selex"
    sito = SITO
    pagine_note = (PAGINA,)
    attivo = True

    def scopri(self, fetcher) -> list[Avviso]:
        return avvisi_da_html(fetcher.get(PAGINA).text)

    def elabora(self, fetcher, avviso: Avviso) -> dict:
        campi, pdf = leggi_scheda(fetcher.get(avviso.url).text)
        motivo = campi.get("motivo del ritiro")
        if pdf:
            testo = scarica_testo_pdf(fetcher, pdf)
            comuni.PDF_SCARICATI[avviso.url] = comuni.PDF_SCARICATI.get(pdf, b"")
            if e_modello_di_richiamo(testo):
                record = record_da_modello(self, avviso, leggi_modello(testo), motivo=motivo_breve(motivo))
                record["pdf_url"] = pdf
                return record
        # cartello non leggibile: bastano i campi della scheda, che sono già separati
        dettagli = {
            "lotti": [campi["lotto"]] if campi.get("lotto") else None,
            "scadenza": campi.get("data di scadenza"),
            "produttore": campi.get("prodotto da"),
            "peso_volume": campi.get("peso"),
            "motivo_esteso": motivo,
        }
        return record_senza_modello(
            self, avviso, denominazione=avviso.titolo, motivo=motivo_breve(motivo),
            categoria_rischio=classifica_rischio(motivo, avviso.titolo), pdf_url=pdf,
            dettagli={k: v for k, v in dettagli.items() if v},
        )
