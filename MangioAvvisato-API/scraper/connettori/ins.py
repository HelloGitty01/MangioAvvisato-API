"""Connettore iN's Mercato (gruppo Pam).

Pagina: https://www.insmercato.it/richiamo-di-prodotto/
Tutti gli avvisi stanno in una sola pagina, uno per riga (.row.elements): data
("23.11.2026"), titolo (h3) e un testo sempre uguale nella forma, con i dati in
grassetto: "... del prodotto <b>X</b> a marchio <b>Y</b>, prodotto da Z presso
..., a causa di <motivo>. Il richiamo riguarda il lotto di produzione <b>L</b>,
confezioni da <b>P</b> con termine minimo di conservazione <b>S</b>."
Non ci sono PDF né pagine singole: l'indirizzo dell'avviso è quello della pagina
con data e titolo dopo il #, così ogni avviso ha un identificativo stabile.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from ..links import norm
from ..parse import parse_italian_date
from .base import Avviso, Connettore
from .comuni import AvvisoScartato, classifica_rischio, motivo_breve, sembra_alimentare

PAGINA = "https://www.insmercato.it/richiamo-di-prodotto/"


def _dopo(blocco, frase: str) -> str | None:
    """Testo in grassetto che segue la frase indicata, nel paragrafo."""
    for b in blocco.find_all(["strong", "b"]):
        prima = b.find_previous(string=True)
        while prima is not None and not prima.strip():
            prima = prima.find_previous(string=True)
        if prima and re.search(frase + r"\s*$", " ".join(prima.split()), re.I):
            valore = " ".join(b.get_text(" ", strip=True).split())
            return valore or None
    return None


def campi_da_testo(blocco) -> dict:
    testo = " ".join(blocco.get_text(" ", strip=True).split())
    testo = re.sub(r"\s+([,.])", r"\1", testo)
    produttore = re.search(r"prodotto da\s+(.+?)(?:\s+presso\b|,\s*a causa)", testo, re.I)
    sede = re.search(r"presso (?:lo stabilimento(?: di)?\s+)?(.+?),\s*a causa", testo, re.I)
    motivo = re.search(r"a causa di\s+(.+?)\.\s", testo + " ", re.I)
    return {
        "prodotto": _dopo(blocco, r"del prodotto"),
        "marca": _dopo(blocco, r"a marchio"),
        "lotto": _dopo(blocco, r"lotto di produzione"),
        "peso_volume": _dopo(blocco, r"confezioni da"),
        "scadenza": _dopo(blocco, r"termine minimo di conservazione|data di scadenza"),
        "produttore": produttore.group(1).strip() if produttore else None,
        "sede_stabilimento": sede.group(1).strip() if sede else None,
        "motivo": re.sub(r"^(una?|la|il|lo)\s+", "", motivo.group(1).strip(), flags=re.I) if motivo else None,
    }


def avvisi_da_html(html: str, base: str = PAGINA) -> list[Avviso]:
    soup = BeautifulSoup(html, "html.parser")
    avvisi: dict[str, Avviso] = {}
    for riga in soup.select(".row.elements"):
        titolo = riga.find(["h2", "h3"])
        data = riga.select_one(".date")
        if not titolo or not data:
            continue
        nome = " ".join(titolo.get_text(" ", strip=True).split())
        data_iso = parse_italian_date(data.get_text(strip=True).replace(".", "/"))
        slug = re.sub(r"[^a-z0-9]+", "-", norm(f"{data_iso or ''} {nome}")).strip("-")[:70]
        url = f"{base}#{slug}"
        testo = riga.select_one(".text") or riga
        avvisi.setdefault(url, Avviso(url=url, titolo=nome, data=data_iso, extra=campi_da_testo(testo)))
    return list(avvisi.values())


class Ins(Connettore):
    id = "ins"
    nome = "iN's Mercato"
    sito = "https://www.insmercato.it/"
    pagine_note = (PAGINA,)
    attivo = False   # da accendere dopo un giro di prova

    def scopri(self, fetcher) -> list[Avviso]:
        return avvisi_da_html(fetcher.get(PAGINA).text)

    def elabora(self, fetcher, avviso: Avviso) -> dict:
        c = avviso.extra
        if not sembra_alimentare(avviso.titolo, c.get("prodotto")):
            raise AvvisoScartato("prodotto non alimentare")
        dettagli = {
            "lotti": [c["lotto"]] if c.get("lotto") else None,
            "scadenza": c.get("scadenza"),
            "produttore": c.get("produttore"),
            "sede_stabilimento": c.get("sede_stabilimento"),
            "peso_volume": c.get("peso_volume"),
            "motivo_esteso": c.get("motivo"),
        }
        denominazione = " ".join(x for x in (c.get("prodotto"), c.get("marca")) if x) or avviso.titolo
        return self.record_base(
            avviso, denominazione=denominazione, marca=c.get("marca"), motivo=motivo_breve(c.get("motivo")),
            categoria_rischio=classifica_rischio(c.get("motivo"), avviso.titolo),
            dettagli={k: v for k, v in dettagli.items() if v},
        )
