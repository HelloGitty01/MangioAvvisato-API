"""Avvisa i motori di ricerca che usano IndexNow (Bing, Yandex, Seznam, Naver…)
delle pagine nuove o cambiate, subito dopo la pubblicazione.

Google non usa IndexNow: per Google c'è la sitemap.

    python -m scraper.indexnow prepara [--tutte]   # prima della pubblicazione
    python -m scraper.indexnow invia               # dopo la pubblicazione

"prepara" confronta la sitemap appena generata (public/sitemap.xml) con quella
ancora online e scrive in indexnow.txt gli indirizzi nuovi o con una data di
modifica diversa; con --tutte li scrive tutti. "invia" li manda all'endpoint
comune, che li gira agli altri motori. Va fatto dopo la pubblicazione, così chi
arriva trova già la pagina nuova. Un errore non ferma mai il workflow.

La chiave non è un segreto: serve solo a dimostrare che il sito è nostro, ed è
pubblicata in static/<chiave>.txt.
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

import requests

from .pagine import SITO

log = logging.getLogger("mangioavvisato.indexnow")

CHIAVE = "849a65739f7df7d4a722e53f0e519dca"
ENDPOINT = "https://api.indexnow.org/indexnow"
MAX_URL = 10_000          # limite di IndexNow per una richiesta
ELENCO = Path("indexnow.txt")
_VOCE = re.compile(r"<loc>([^<]+)</loc>\s*(?:<lastmod>([^<]*)</lastmod>)?")


def voci_sitemap(xml: str) -> dict[str, str]:
    """{indirizzo: data di modifica} dalla sitemap."""
    return {u.replace("&amp;", "&"): d or "" for u, d in _VOCE.findall(xml)}


def da_inviare(nuova: dict[str, str], online: dict[str, str] | None) -> list[str]:
    """Indirizzi nuovi o cambiati; tutti se non si conosce la sitemap online."""
    if online is None:
        return list(nuova)
    return [u for u, d in nuova.items() if online.get(u) != d]


def prepara(public: Path, tutte: bool) -> list[str]:
    nuova = voci_sitemap((public / "sitemap.xml").read_text(encoding="utf-8"))
    online = None
    if not tutte:
        try:
            r = requests.get(SITO + "sitemap.xml", timeout=30)
            r.raise_for_status()
            online = voci_sitemap(r.text)
        except requests.RequestException as e:
            # senza la sitemap online non si sa cosa è cambiato: meglio non
            # mandare niente che mandare tutto a ogni esecuzione
            log.warning("Sitemap online non leggibile (%s): nessun avviso a IndexNow", e)
            return []
    urls = da_inviare(nuova, online)[:MAX_URL]
    ELENCO.write_text("\n".join(urls) + ("\n" if urls else ""), encoding="utf-8")
    log.info("IndexNow: %d indirizzi da segnalare", len(urls))
    return urls


def invia() -> int:
    if not ELENCO.exists():
        return 0
    urls = [u for u in ELENCO.read_text(encoding="utf-8").split() if u]
    if not urls:
        log.info("IndexNow: niente di nuovo da segnalare")
        return 0
    host = re.sub(r"^https?://|/.*$", "", SITO)
    corpo = {"host": host, "key": CHIAVE, "keyLocation": f"{SITO}{CHIAVE}.txt", "urlList": urls}
    try:
        r = requests.post(ENDPOINT, json=corpo, timeout=60,
                          headers={"Content-Type": "application/json; charset=utf-8"})
    except requests.RequestException as e:
        log.warning("IndexNow non raggiungibile: %s", e)
        return 0
    # 200 e 202 = ricevuto; 403 = chiave non trovata sul sito; 422 = indirizzi non del sito; 429 = troppe richieste
    if r.status_code in (200, 202):
        log.info("IndexNow: segnalati %d indirizzi (risposta %d)", len(urls), r.status_code)
    else:
        log.warning("IndexNow ha risposto %d: %s", r.status_code, r.text[:300])
    return len(urls)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="comando", required=True)
    pp = sub.add_parser("prepara")
    pp.add_argument("--public", type=Path, default=Path("public"))
    pp.add_argument("--tutte", action="store_true", help="segnala tutte le pagine della sitemap")
    sub.add_parser("invia")
    a = p.parse_args(argv)
    if a.comando == "prepara":
        prepara(a.public, a.tutte)
    else:
        invia()
    return 0


if __name__ == "__main__":
    sys.exit(main())
