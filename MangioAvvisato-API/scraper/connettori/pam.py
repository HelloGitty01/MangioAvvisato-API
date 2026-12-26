"""Connettore Pam Panorama.

Elenco: https://www.pampanorama.it/richiami
Fino a dicembre 2026 ogni richiamo era una scheda (.CallBackSectionCardWrapper)
con data ("31/8/2026"), titolo e link. Dal 23/12/2026 circa la pagina è cambiata
(voci raggruppate per anno, data scritta "21 dicembre 2026"): da allora si
prende ogni link a /richiami/<slug> che ha una data nel testo, senza dipendere
dai nomi delle classi. La pagina contiene un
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
                     record_da_modello, scarica_testo_pdf, record_senza_modello)

SITO = "https://www.pampanorama.it/"
PAGINA = "https://www.pampanorama.it/richiami"


_MESI = {m: i for i, m in enumerate(
    ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"], start=1)}
_DATA = re.compile(
    r"\b(\d{1,2})\s*(?:[/.-]\s*(\d{1,2})\s*[/.-]|\s+([a-zà]{3,})\.?\s+)\s*(\d{4})\b", re.I)
_SLUG = re.compile(r"/richiami/[^/?#]+/?$")


def _data(testo: str) -> tuple[str | None, str]:
    """Data trovata nel testo (AAAA-MM-GG) e il testo senza la data."""
    for m in _DATA.finditer(testo):
        g, mese_num, mese_nome, anno = m.groups()
        mese = int(mese_num) if mese_num else _MESI.get((mese_nome or "")[:3].lower())
        try:
            from datetime import date
            d = date(int(anno), int(mese), int(g)) if mese else None
        except ValueError:
            d = None
        if d:
            return d.isoformat(), (testo[:m.start()] + " " + testo[m.end():])
    return None, testo


def _titolo(link, resto: str) -> str:
    # un titolo dichiarato (h2/h3/h4 o classe con "title"/"titolo") vale più del testo intero
    el = link.find(["h2", "h3", "h4", "h5"]) or link.find(class_=re.compile("title|titolo", re.I))
    testo = el.get_text(" ", strip=True) if el else resto
    return " ".join(testo.split()).strip(" -–|·,")


def avvisi_da_html(html: str, base: str = SITO) -> list[Avviso]:
    soup = BeautifulSoup(html, "html.parser")
    avvisi: dict[str, Avviso] = {}
    # struttura vecchia (fino a dicembre 2026): schede .CallBackSectionCardWrapper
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
    if avvisi:
        return list(avvisi.values())
    # struttura nuova, senza affidarsi ai nomi delle classi: ogni link a /richiami/<slug>
    # con una data nel testo (del link o del suo riquadro) è un richiamo.
    for link in soup.find_all("a", href=True):
        url = urljoin(base, link["href"])
        if not _SLUG.search(url.split("?")[0]) or url in avvisi:
            continue
        testo = " ".join(link.get_text(" ", strip=True).split())
        data, resto = _data(testo)
        riquadro = link.parent
        if data is None and riquadro is not None and len(riquadro.find_all("a", href=_SLUG)) == 1:
            # data accanto al link, nello stesso riquadro (che contiene solo questo richiamo)
            testo_riquadro = " ".join(riquadro.get_text(" ", strip=True).split())
            if len(_DATA.findall(testo_riquadro)) == 1:
                data, _ = _data(testo_riquadro)
        titolo = _titolo(link, resto)
        if data and titolo:
            avvisi[url] = Avviso(url=url, titolo=titolo, data=data)
    return list(avvisi.values())


_PDF_AZIENDALI = re.compile(r"parte\W*generale|codice\W*etico|regolament|modello\W*organizzativo|privacy|cookie", re.I)


def leggi_dettaglio(html: str, base: str = SITO) -> tuple[str | None, str]:
    """PDF del richiamo (se c'è) e testo della pagina."""
    soup = BeautifulSoup(html, "html.parser")
    for x in soup.find_all(["script", "style", "svg", "header", "footer", "nav"]):
        x.decompose()
    h1 = soup.find("h1")
    contenitore = h1.find_parent(["article", "section", "main"]) if h1 else None
    # PDF del richiamo: prima quelli vicino al titolo, mai i documenti aziendali del piè di pagina
    candidati = [a["href"] for a in (contenitore or soup).find_all("a", href=True)]
    candidati += [a["href"] for a in soup.find_all("a", href=True)]
    pdf = next((urljoin(base, h) for h in candidati
                if ".pdf" in h.lower() and not _PDF_AZIENDALI.search(h)), None)
    testo = (contenitore or soup.body or soup).get_text(" ", strip=True)
    return pdf, " ".join(testo.split())


def motivo_da_testo(testo: str) -> str | None:
    m = re.search(r"motivo del richiamo è(?: dovuto)?(?: a| alla| al)?\s+(.+?)\.(?:\s|$)", testo, re.I)
    if not m:   # pagine nuove: "... ha rilevato la presenza di alcaloidi ... borragine."
        m = re.search(r"\b((?:presenza|possibile presenza|rischio) d[ie]\w*\s.+?)\.(?:\s|$)", testo, re.I)
    return m.group(1).strip() if m else None


class Pam(Connettore):
    id = "pam"
    nome = "Pam Panorama"
    sito = SITO
    pagine_note = (PAGINA,)
    attivo = True

    def scopri(self, fetcher) -> list[Avviso]:
        return avvisi_da_html(fetcher.get(PAGINA, con_browser=True).text)   # elenco costruito con JavaScript

    def elabora(self, fetcher, avviso: Avviso) -> dict:
        pdf, testo_pagina = leggi_dettaglio(fetcher.get(avviso.url, con_browser=True).text)
        motivo = motivo_da_testo(testo_pagina)
        if pdf:
            testo = scarica_testo_pdf(fetcher, pdf)
            # il ciclo principale cerca il PDF sotto l'indirizzo dell'avviso (per le foto)
            comuni.PDF_SCARICATI[avviso.url] = comuni.PDF_SCARICATI.get(pdf, b"")
            if e_modello_di_richiamo(testo):
                record = record_da_modello(self, avviso, leggi_modello(testo), motivo=motivo_breve(motivo))
                record["pdf_url"] = pdf
                return record
        return record_senza_modello(
            self, avviso, denominazione=avviso.titolo, motivo=motivo_breve(motivo),
            categoria_rischio=classifica_rischio(motivo, avviso.titolo), pdf_url=pdf,
        )
