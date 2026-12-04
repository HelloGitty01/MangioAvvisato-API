"""Pagine della guida, scritte in Markdown in contenuti/guida/.

Ogni file è "NN-slug.md": prima alcune righe "chiave: valore" (titolo, breve,
descrizione), poi una riga "---" e il testo. Il Markdown supportato è quello che
serve qui: titoli ##, paragrafi, elenchi "- ", **grassetto** e ancore {#id} sui titoli.
Il numero davanti al nome decide l'ordine; i primi tre file sono i riquadri della home.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path

CARTELLA = Path(__file__).resolve().parent.parent / "contenuti" / "guida"


@dataclass
class Voce:
    slug: str
    titolo: str
    breve: str
    descrizione: str
    testo: str


def leggi(cartella: Path = CARTELLA) -> list[Voce]:
    voci = []
    for f in sorted(cartella.glob("*.md")):
        intestazione, _, testo = f.read_text(encoding="utf-8").partition("\n---\n")
        meta = dict(riga.split(":", 1) for riga in intestazione.splitlines() if ":" in riga)
        meta = {k.strip(): v.strip() for k, v in meta.items()}
        voci.append(Voce(slug=re.sub(r"^\d+-", "", f.stem), titolo=meta.get("titolo", f.stem),
                         breve=meta.get("breve", ""), descrizione=meta.get("descrizione", ""), testo=testo.strip()))
    return voci


def _inline(testo: str) -> str:
    t = html.escape(testo, quote=False)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)


def in_html(testo: str) -> str:
    blocchi, elenco = [], []

    def chiudi_elenco():
        if elenco:
            blocchi.append("<ul>" + "".join(f"<li>{_inline(x)}</li>" for x in elenco) + "</ul>")
            elenco.clear()

    paragrafo: list[str] = []

    def chiudi_paragrafo():
        if paragrafo:
            blocchi.append(f"<p>{_inline(' '.join(paragrafo))}</p>")
            paragrafo.clear()

    for riga in testo.splitlines():
        r = riga.strip()
        if not r:
            chiudi_paragrafo(); chiudi_elenco()
        elif r.startswith("## "):
            chiudi_paragrafo(); chiudi_elenco()
            m = re.match(r"## (.+?)(?:\s*\{#([\w-]+)\})?$", r)
            ancora = f' id="{m.group(2)}"' if m.group(2) else ""
            blocchi.append(f"<h2{ancora}>{_inline(m.group(1))}</h2>")
        elif r.startswith("- "):
            chiudi_paragrafo()
            elenco.append(r[2:])
        else:
            chiudi_elenco()
            paragrafo.append(r)
    chiudi_paragrafo(); chiudi_elenco()
    return "\n".join(blocchi)


def genera(out_dir: Path, pagina, sito: str, riquadro_app: str) -> list[str]:
    """Scrive guida/index.html e una pagina per voce; restituisce gli indirizzi per la sitemap."""
    voci = leggi()
    cartella = out_dir / "guida"
    cartella.mkdir(parents=True, exist_ok=True)
    indirizzi = [f"{sito}guida/index.html"]
    elenco = "".join(f'<li><a href="{v.slug}.html"><strong>{html.escape(v.titolo)}</strong></a><br>'
                     f'<span class="tenue">{html.escape(v.breve)}</span></li>' for v in voci)
    corpo = f"""<h1>La guida ai richiami alimentari</h1>
<p class="sotto">Cosa sono i richiami, chi li decide e cosa fare quando ti riguardano.</p>
<section class="riquadro guida"><ul class="voci-guida">{elenco}</ul></section>
{riquadro_app}"""
    (cartella / "index.html").write_text(pagina(
        "Guida ai richiami alimentari | MangioAvvisato",
        "Cosa sono i richiami alimentari, perché vengono disposti, chi li pubblica e cosa fare se hai in casa un prodotto richiamato.",
        f"{sito}guida/index.html", corpo), encoding="utf-8")
    for v in voci:
        altre = "".join(f'<li><a href="{x.slug}.html">{html.escape(x.titolo)}</a></li>' for x in voci if x.slug != v.slug)
        corpo = f"""<p class="briciole"><a href="index.html">Guida</a> › {html.escape(v.titolo)}</p>
<h1>{html.escape(v.titolo)}</h1>
<article class="testo-guida">
{in_html(v.testo)}
</article>
<p class="tenue">Queste informazioni hanno scopo divulgativo e non sostituiscono le comunicazioni ufficiali del Ministero della Salute e delle autorità sanitarie.</p>
<section class="riquadro"><h2>Leggi anche</h2><ul>{altre}</ul></section>
{riquadro_app}"""
        (cartella / f"{v.slug}.html").write_text(pagina(
            f"{v.titolo} | MangioAvvisato", v.descrizione, f"{sito}guida/{v.slug}.html", corpo), encoding="utf-8")
        indirizzi.append(f"{sito}guida/{v.slug}.html")
    return indirizzi
