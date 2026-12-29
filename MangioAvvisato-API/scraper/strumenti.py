"""Pagina del segnalibro per raccogliere a mano la pagina Esselunga.

static/strumenti/raccogli-esselunga.js è il sorgente; questo modulo scrive
static/strumenti/esselunga.html con il segnalibro (il sorgente in un link
javascript:). Dopo aver cambiato il .js: python -m scraper.strumenti
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from urllib.parse import quote

CARTELLA = Path(__file__).resolve().parent.parent / "static" / "strumenti"
CARICA = "https://github.com/HelloGitty01/mangioavvisato-api/upload/main/MangioAvvisato-API/manuale"


def segnalibro(js: str) -> str:
    righe = [r for r in js.splitlines() if not r.strip().startswith("//")]
    if any(re.search(r"[;{},)]\s*//", r) for r in righe):
        raise ValueError("commento a fine riga nel segnalibro: spostalo su una riga a sé")
    codice = re.sub(r"\s+", " ", " ".join(r.strip() for r in righe)).strip()
    return "javascript:" + quote(codice, safe="(){}[];,.:=+-*/!?&|<>'\"_$\\^~ ")


def pagina(js: str) -> str:
    link = html.escape(segnalibro(js), quote=True)
    return f"""<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Raccogli i richiami Esselunga · MangioAvvisato</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:640px;margin:2rem auto;padding:0 1rem;line-height:1.55;color:#1d2433}}
h1{{font-size:1.4rem}} ol li{{margin:.6rem 0}}
.segnalibro{{display:inline-block;padding:.6rem 1rem;border-radius:8px;background:#E8590C;color:#fff;font-weight:600;text-decoration:none;cursor:grab}}
.nota{{color:#5a6170;font-size:.92rem}} code{{background:#f1f2f5;padding:0 .25rem;border-radius:4px}}
</style></head><body>
<h1>Raccogli i richiami Esselunga</h1>
<p>Da dicembre 2026 il sito Esselunga non risponde ai server di MangioAvvisato, ma si apre dal browser di casa.
Con questo segnalibro la pagina dei richiami si raccoglie da qui e si manda a MangioAvvisato con un file.</p>
<p><strong>Una volta sola:</strong> trascina questo pulsante nella barra dei preferiti del browser (computer):</p>
<p><a class="segnalibro" href="{link}">MangioAvvisato: raccogli</a></p>
<p><strong>Ogni volta:</strong></p>
<ol>
<li>Apri <a href="https://www.esselunga.it/it-it/servizio-clienti/allerte-e-richiami.html">la pagina Allerte e richiami di Esselunga</a> e aspetta che sia caricata.</li>
<li>Clicca il segnalibro <em>MangioAvvisato: raccogli</em>. Dopo qualche secondo il browser scarica un file
<code>esselunga-…json</code> (contiene la pagina e solo i PDF dei richiami nuovi).</li>
<li>Apri <a href="{CARICA}">la cartella <code>manuale</code> su GitHub</a>, trascina il file e premi <em>Commit changes</em>.</li>
</ol>
<p>Fatto: l'aggiornamento parte da solo e in pochi minuti i richiami nuovi sono nell'app.</p>
<p class="nota">Il file si usa solo se il sito Esselunga è ancora bloccato e vale 7 giorni, poi si cancella da solo.
Non serve farlo tutti i giorni: basta quando sai, o sospetti, che Esselunga ha pubblicato un richiamo.</p>
</body></html>
"""


def scrivi() -> Path:
    js = (CARTELLA / "raccogli-esselunga.js").read_text(encoding="utf-8")
    out = CARTELLA / "esselunga.html"
    out.write_text(pagina(js), encoding="utf-8")
    return out


if __name__ == "__main__":
    print(scrivi())
