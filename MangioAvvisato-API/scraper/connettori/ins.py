"""Connettore iN's Mercato (gruppo Pam).

Pagina: https://www.insmercato.it/richiamo-di-prodotto/
Tutti gli avvisi stanno in una sola pagina, uno per riga (.row.elements): data
("23.11.2026"), titolo (h3) e un testo sempre uguale nella forma, con i dati in
grassetto: "... del prodotto <b>X</b> a marchio <b>Y</b>, prodotto da Z presso
..., a causa di <motivo>. Il richiamo riguarda il lotto di produzione <b>L</b>,
confezioni da <b>P</b> con termine minimo di conservazione <b>S</b>."
Il testo non è sempre identico (motivo "a causa di", "in quanto", "per presenza di";
un lotto o un elenco di lotti): si leggono le varianti, e un dato che non si trova resta
vuoto. Ogni avviso ha un'immagine del prodotto, salvata come foto del richiamo.
Non ci sono PDF né pagine singole: l'indirizzo dell'avviso è quello della pagina
con data e titolo dopo il #, così ogni avviso ha un identificativo stabile.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..links import norm
from ..parse import parse_italian_date
from .base import Avviso, Connettore
from .comuni import AvvisoScartato, classifica_rischio, motivo_breve, record_senza_modello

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


MOTIVO = [
    r"a causa (?:di|della|del|dello|dei|delle|degli)\s+(.+?)\.(?:\s|$)",
    r"in quanto\s+(.+?)\.(?:\s|$)",
    r"per (?:il riscontro di |la |una )?((?:possibile |potenziale |presunta )?(?:presenza|residui|contaminazione|superamento)\b.+?)\.(?:\s|$)",
    r"\b((?:possibile |potenziale )?(?:presenza|residui|contaminazione|superamento) d\w*\s.+?)\.(?:\s|$)",
]


def _motivo(testo: str) -> str | None:
    for regola in MOTIVO:
        m = re.search(regola, testo, re.I)
        if m:
            return re.sub(r"^(una?|la|il|lo)\s+", "", m.group(1).strip(" ,;"), flags=re.I)
    return None


def _lotti(testo: str) -> list[str]:
    """"lotto di produzione 034692, confezioni da ..." / "dei seguenti lotti di produzione: 63527, 63528 e 63816."
    Si tengono solo i codici con almeno una cifra; "tutti i lotti" non dà lotti."""
    m = re.search(r"lott[oi](?: di produzione)?(?: n\.?| numer[oi])?\s*:?\s*(.+?)"
                  r"(?:,\s*confezion|\s+con\s+(?:termine|data|tmc|scadenza)|\s+(?:aventi|e con|con il)\b|\.(?:\s|$)|$)", testo, re.I)
    if not m:
        return []
    return list(dict.fromkeys(c for c in re.findall(r"[A-Za-z0-9][A-Za-z0-9/.\-]*[A-Za-z0-9]|\d", m.group(1))
                              if re.search(r"\d", c) and not re.fullmatch(r"\d{1,2}", c)))


def _lotti_elenco(blocco) -> list[str]:
    """Lotti scritti come elenco puntato dopo "dei seguenti lotti di produzione." (uno per riga)."""
    lotti = []
    for li in blocco.find_all("li"):
        voce = " ".join(li.get_text(" ", strip=True).split()).strip(" ;.,")
        codice = re.match(r"(?:lotto\s*:?\s*)?([A-Za-z0-9][A-Za-z0-9/.\-]*)", voce, re.I)
        if codice and re.search(r"\d", codice.group(1)):
            lotti.append(codice.group(1))
    return list(dict.fromkeys(lotti))


def campi_da_testo(blocco) -> dict:
    testo = " ".join(blocco.get_text(" ", strip=True).split())
    testo = re.sub(r"\s+([,.:;])", r"\1", testo)
    produttore = re.search(r"prodotto da\s+(.+?)(?:\s+presso\b|,\s*a causa|,\s*in quanto|\.\s+(?=[A-Z][a-z]))", testo)
    sede = re.search(r"presso (?:lo stabilimento(?: di)?\s+)?(.+?),\s*(?:a causa|in quanto|per)\b", testo, re.I)
    peso = re.search(r"confezion[ei] da\s+(\d+(?:[.,]\d+)?\s?(?:g|gr|kg|ml|cl|l)\b)", testo, re.I)
    scadenza = re.search(r"(?:termine minimo di conservazione|tmc|data di scadenza|scadenza)\s*(?:al|il|:)?\s*"
                         r"(\d{1,2}[/.]\d{1,2}[/.]\d{2,4})", testo, re.I)
    marca = _dopo(blocco, r"a marchio") or (lambda m: m.group(1).strip() if m else None)(
        re.search(r"a marchio\s+(.+?)(?:,|\s+prodotto\b)", testo, re.I))
    return {
        "prodotto": _dopo(blocco, r"del prodotto"),
        "marca": marca,
        "lotti": _lotti_elenco(blocco) or _lotti(testo),
        "peso_volume": _dopo(blocco, r"confezioni da") or (peso.group(1) if peso else None),
        "scadenza": scadenza.group(1) if scadenza else None,
        "produttore": produttore.group(1).strip() if produttore else None,
        "sede_stabilimento": sede.group(1).strip() if sede else None,
        "motivo": _motivo(testo),
        "testo": testo,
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
        foto = riga.select_one(".images img[src]") or riga.select_one("img[src]")
        campi = campi_da_testo(testo)
        campi["foto"] = urljoin(base, foto["src"]) if foto else None
        avvisi.setdefault(url, Avviso(url=url, titolo=nome, data=data_iso, extra=campi))
    return list(avvisi.values())


class Ins(Connettore):
    id = "ins"
    nome = "iN's Mercato"
    sito = "https://www.insmercato.it/"
    pagine_note = (PAGINA,)
    attivo = True

    def scopri(self, fetcher) -> list[Avviso]:
        return avvisi_da_html(fetcher.get(PAGINA).text)

    def elabora(self, fetcher, avviso: Avviso) -> dict:
        c = avviso.extra
        dettagli = {
            "lotti": c.get("lotti") or None,
            "scadenza": c.get("scadenza"),
            "produttore": c.get("produttore"),
            "sede_stabilimento": c.get("sede_stabilimento"),
            "peso_volume": c.get("peso_volume"),
            "motivo_esteso": c.get("motivo"),
        }
        denominazione = " ".join(x for x in (c.get("prodotto"), c.get("marca")) if x) or avviso.titolo
        record = record_senza_modello(
            self, avviso, c.get("prodotto"), denominazione=denominazione, marca=c.get("marca"), motivo=motivo_breve(c.get("motivo")),
            categoria_rischio=classifica_rischio(c.get("motivo"), c.get("testo"), avviso.titolo),
            dettagli={k: v for k, v in dettagli.items() if v},
        )
        if c.get("foto"):
            record["_foto_url"] = c["foto"]
        return record
