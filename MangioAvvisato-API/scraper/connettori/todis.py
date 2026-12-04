"""Connettore Todis.

Elenco: https://www.todis.it/allerte-alimentari/ (WordPress con Elementor)
Ogni avviso è un widget di testo con un titolo h2 ("Ritiro <prodotto> – Lotto ...
| data di scadenza ..."), un paragrafo con il motivo ("... è stato richiamato per
<motivo>.") e il link "Maggiori informazioni" al PDF. Il PDF è spesso il modello
ministeriale; a volte è solo un'immagine, e allora si usano il titolo e il motivo
del paragrafo, senza lotti (il lotto scritto nel titolo non è abbastanza sicuro).
Gli avvisi generici senza titolo "Ritiro/Richiamo" (etichette dell'olio) si ignorano.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import Avviso, Connettore
from .comuni import (AvvisoScartato, classifica_rischio, e_modello_di_richiamo, leggi_modello, motivo_breve,
                     record_da_modello, scarica_testo_pdf, sembra_alimentare)

PAGINA = "https://www.todis.it/allerte-alimentari/"


def prodotto_da_titolo(titolo: str) -> str:
    """"Ritiro Uva Sultanina 250 gr  Solo Sano – Lotto 25365 | data ..." -> "Uva Sultanina 250 gr Solo Sano"."""
    t = re.sub(r"^\s*(ritiro|richiamo)\s+", "", titolo, flags=re.I)
    t = re.split(r"\s+[–-]\s+lotto\b|\s+lotto\b|\s*\|", t, maxsplit=1, flags=re.I)[0]
    return " ".join(t.split())


def motivo_da_testo(testo: str) -> str | None:
    m = re.search(r"richiamat\w*\s+(?:per|in quanto|a causa)\s+(.+?)(?:\.\s|\.$)", testo, re.I)
    return m.group(1).strip() if m else None


def avvisi_da_html(html: str, base: str = PAGINA) -> list[Avviso]:
    soup = BeautifulSoup(html, "html.parser")
    avvisi: dict[str, Avviso] = {}
    for widget in soup.select(".elementor-widget-container"):
        titolo = widget.find("h2")
        link = next((a for a in widget.select("a[href]") if ".pdf" in a["href"].lower()), None)
        if not titolo or not link:
            continue
        riga = " ".join(titolo.get_text(" ", strip=True).split())
        if not re.match(r"(ritiro|richiamo)\b", riga, re.I):
            continue
        testo = " ".join(p.get_text(" ", strip=True) for p in widget.find_all("p"))
        url = urljoin(base, link["href"]).split("?")[0]
        avvisi.setdefault(url, Avviso(url=url, titolo=prodotto_da_titolo(riga),
                                      extra={"riga": riga, "motivo": motivo_da_testo(" ".join(testo.split()))}))
    return list(avvisi.values())


class Todis(Connettore):
    id = "todis"
    nome = "Todis"
    sito = "https://www.todis.it/"
    pagine_note = (PAGINA,)
    attivo = False   # da accendere dopo un giro di prova

    def scopri(self, fetcher) -> list[Avviso]:
        return avvisi_da_html(fetcher.get(PAGINA).text)

    def elabora(self, fetcher, avviso: Avviso) -> dict:
        if not sembra_alimentare(avviso.titolo):
            raise AvvisoScartato("prodotto non alimentare")
        motivo = avviso.extra.get("motivo")
        testo = scarica_testo_pdf(fetcher, avviso.url)
        if e_modello_di_richiamo(testo):
            return record_da_modello(self, avviso, leggi_modello(testo), motivo=motivo_breve(motivo))
        return self.record_base(
            avviso, denominazione=avviso.titolo, motivo=motivo_breve(motivo),
            categoria_rischio=classifica_rischio(motivo, avviso.titolo), pdf_url=avviso.url,
        )
