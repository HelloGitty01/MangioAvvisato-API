"""Pagine HTML del sito, una per richiamo, più elenchi mensili e sitemap.

Servono a far trovare MangioAvvisato su Google a chi cerca un richiamo
specifico ("richiamo <prodotto> <marca>"). Sono generate a ogni
pubblicazione dagli stessi dati dell'API: nessun lavoro a mano.
"""
from __future__ import annotations

import html
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from . import immagini as foto

SITO = "https://hellogitty01.github.io/MangioAvvisato-API/"
PLAY_STORE = "https://play.google.com/store/apps/details?id=it.hellogitty.mangioavvisato"
ULTIMI_IN_ELENCO = 60

MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
        "agosto", "settembre", "ottobre", "novembre", "dicembre"]

RISCHI = {
    "microbiologico": "Rischio microbiologico",
    "chimico": "Rischio chimico",
    "fisico": "Corpi estranei",
    "allergeni": "Allergeni",
    "altro": "Altro",
}

_SPAZZATURA = re.compile(r"Inserire immagine[^.]*?(?=$|\n)|Inserire immagine \w+:?", re.I)


def e(testo) -> str:
    return html.escape(str(testo or ""), quote=True)


def pulisci(testo) -> str:
    testo = _SPAZZATURA.sub("", str(testo or ""))
    return re.sub(r"\s+", " ", testo).strip(" :;-")


def data_estesa(iso: str | None) -> str:
    try:
        d = date.fromisoformat((iso or "")[:10])
    except ValueError:
        return ""
    return f"{d.day} {MESI[d.month - 1]} {d.year}"


def nome_mese(chiave: str) -> str:
    anno, mese = chiave.split("-")
    return f"{MESI[int(mese) - 1].capitalize()} {anno}"


def tronca(testo: str, massimo: int) -> str:
    testo = pulisci(testo)
    if len(testo) <= massimo:
        return testo
    taglio = testo[:massimo].rsplit(" ", 1)[0].rstrip(" ·,;-")
    return taglio + "…"


def nome_prodotto(item: dict) -> str:
    return pulisci(item.get("denominazione") or item.get("titolo") or "Prodotto")


def marca(item: dict) -> str:
    d = item.get("dettagli") or {}
    m = pulisci(item.get("marca") or d.get("marchio_identificazione") or "")
    # Nei record più vecchi la "marca" è a volte il nome del prodotto ripetuto.
    return "" if m.lower() == nome_prodotto(item).lower() else m


def frase(testo) -> str:
    """Testi scritti tutti in maiuscolo (frequenti nei moduli) in minuscolo, con l'iniziale maiuscola."""
    testo = pulisci(testo)
    if testo and testo.upper() == testo and sum(c.isalpha() for c in testo) > 12:
        testo = testo.lower()
        testo = testo[0].upper() + testo[1:]
    return testo


def nomi_fonti(item: dict) -> list[str]:
    return [f.get("nome") for f in item.get("fonti_dettaglio") or [] if f.get("nome")] or [item.get("fonte") or "Ministero della Salute"]


# ---------------------------------------------------------------------------
# Struttura comune
# ---------------------------------------------------------------------------

STILE = """
@font-face { font-family: "Figtree"; src: url("figtree-regular.ttf") format("truetype"); font-weight: 400; font-display: swap; }
@font-face { font-family: "Figtree"; src: url("figtree-semibold.ttf") format("truetype"); font-weight: 600; font-display: swap; }
@font-face { font-family: "Figtree"; src: url("figtree-extrabold.ttf") format("truetype"); font-weight: 800; font-display: swap; }
:root { color-scheme:light; --sfondo:#FFF8EC; --superficie:#FFFFFF; --pesca:#FFF1E5; --testo:#2A100F; --tenue:#7A4A3A; --linea:#EBDDD0; --marchio-1:#F55A06; --marchio-2:#D23A0C; --accento:#B9442A; }
*, *::before, *::after { box-sizing: border-box; }
body { margin:0; background:var(--sfondo); color:var(--testo); font-family:"Figtree", system-ui, sans-serif; font-size:1.0625rem; line-height:1.6; }
a { color:var(--accento); text-underline-offset:.18em; }
.contenitore { width:min(820px, 100% - 2rem); margin-inline:auto; }
.testata { display:flex; align-items:center; justify-content:space-between; gap:1rem; flex-wrap:wrap; padding-block:1.1rem; border-bottom:1px solid var(--linea); }
.logo { font-weight:800; font-size:1.35rem; letter-spacing:-.02em; text-decoration:none; }
.logo .m1 { color:var(--marchio-1); } .logo .m2 { color:var(--marchio-2); }
.testata nav a { font-weight:600; text-decoration:none; margin-left:1rem; }
main { padding-block:1.5rem 3rem; }
.briciole { font-size:.9rem; color:var(--tenue); margin:0 0 .75rem; }
.briciole a { color:var(--tenue); }
h1 { font-weight:800; font-size:clamp(1.6rem, 4.5vw, 2.3rem); line-height:1.15; letter-spacing:-.02em; margin:.2rem 0 .4rem; }
.sotto { margin:0 0 1rem; color:var(--tenue); font-weight:600; }
.etichette { display:flex; flex-wrap:wrap; gap:.5rem; margin:0 0 1.5rem; padding:0; list-style:none; }
.etichette li { background:var(--pesca); border:1px solid var(--linea); border-radius:999px; padding:.15rem .75rem; font-size:.9rem; font-weight:600; }
.etichette .revoca { background:#E6F4EA; border-color:#B7DFC2; color:#1F5130; }
.riquadro { background:var(--superficie); border:1px solid var(--linea); border-radius:16px; padding:1.1rem 1.25rem; margin:0 0 1.25rem; }
.riquadro h2 { font-size:1.15rem; margin:0 0 .6rem; }
dl { margin:0; display:grid; grid-template-columns:minmax(0, 11rem) minmax(0, 1fr); gap:.45rem 1rem; }
dt { color:var(--tenue); font-weight:600; }
dd { margin:0; overflow-wrap:anywhere; }
@media (max-width:560px) { dl { grid-template-columns:1fr; gap:0; } dd { margin-bottom:.6rem; } }
.avviso { border-left:0; background:#FDECE6; border-color:#F3C3B2; }
.app { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:1rem; background:var(--pesca); }
.app p { margin:0; max-width:34rem; }
.google-play { display:inline-flex; align-items:center; gap:.7rem; padding:.55rem 1.2rem .55rem .9rem; border-radius:12px; background:#111; color:#fff; text-decoration:none; font-weight:800; font-size:1.2rem; line-height:1.1; }
.google-play:hover { background:#333; }
.google-play span { display:flex; flex-direction:column; }
.google-play small { font-size:.68rem; font-weight:600; text-transform:uppercase; letter-spacing:.04em; }
.elenco { list-style:none; margin:0; padding:0; }
.elenco li { border-bottom:1px solid var(--linea); padding:.7rem 0; display:flex; align-items:center; gap:.85rem; }
.elenco .voce { min-width:0; }
.miniatura { flex:none; width:56px; height:56px; border-radius:10px; background:var(--pesca); border:1px solid var(--linea); display:flex; align-items:center; justify-content:center; overflow:hidden; }
.miniatura img { width:100%; height:100%; object-fit:contain; }
.miniatura svg { width:22px; height:22px; color:var(--tenue); opacity:.55; }
.senza-foto { display:flex; align-items:center; gap:.75rem; background:var(--pesca); border:1px dashed var(--linea); border-radius:12px; padding:.8rem 1rem; margin:0 0 1rem; color:var(--tenue); font-size:.95rem; }
.senza-foto svg { flex:none; width:28px; height:28px; opacity:.6; }
.elenco a { font-weight:600; text-decoration:none; color:var(--testo); }
.elenco a:hover { color:var(--accento); text-decoration:underline; }
.elenco .info { display:block; font-size:.92rem; color:var(--tenue); }
.mesi { display:flex; flex-wrap:wrap; gap:.4rem .9rem; padding:0; list-style:none; }
.tenue { color:var(--tenue); font-size:.92rem; }
.cerca { margin:0 0 1.25rem; }
.cerca label { display:block; font-weight:600; margin-bottom:.4rem; }
.cerca input { width:100%; font:inherit; padding:.7rem .9rem; border:1.5px solid var(--linea); border-radius:12px; background:var(--superficie); color:var(--testo); }
.cerca input:focus { outline:3px solid var(--marchio-1); outline-offset:1px; }
.cerca .stato-ricerca { font-size:.92rem; color:var(--tenue); margin:.5rem 0 0; }
.foto { display:grid; grid-template-columns:repeat(auto-fit, minmax(min(220px, 100%), 1fr)); gap:.75rem; margin:0 0 1rem; }
.foto figure { margin:0; background:var(--pesca); border:1px solid var(--linea); border-radius:12px; padding:.5rem; display:flex; flex-direction:column; align-items:center; }
.foto a { display:block; line-height:0; }
.foto img { max-width:100%; max-height:280px; width:auto; height:auto; border-radius:8px; }
.foto figcaption { font-size:.85rem; color:var(--tenue); margin-top:.35rem; text-align:center; }
footer { border-top:1px solid var(--linea); padding-block:1.5rem 2.5rem; color:var(--tenue); font-size:.9rem; }
"""

LOGO_PLAY = (
    '<svg viewBox="0 0 24 26" width="24" height="26" aria-hidden="true">'
    '<path fill="#00D7FE" d="M1.1.6C.8.9.6 1.4.6 2v22c0 .6.2 1.1.5 1.4l.1.1L13.5 13.2v-.3L1.2.5z"/>'
    '<path fill="#FFCE00" d="M17.6 17.3l-4.1-4.1v-.3l4.1-4.1.1.1 4.9 2.8c1.4.8 1.4 2.1 0 2.9l-4.9 2.8z"/>'
    '<path fill="#FF3A44" d="M17.7 17.2L13.5 13 1.1 25.4c.5.5 1.2.5 2.1.1l14.5-8.3"/>'
    '<path fill="#00F076" d="M17.7 8.9L3.2.6C2.3.1 1.6.2 1.1.7L13.5 13z"/></svg>'
)

RIQUADRO_APP = f"""<section class="riquadro app" aria-label="L'app MangioAvvisato">
  <p><strong>Vuoi saperlo subito la prossima volta?</strong> MangioAvvisato è l'app gratuita, senza pubblicità, che ti avvisa appena esce un richiamo alimentare e controlla il lotto con la fotocamera.</p>
  <a class="google-play" href="{PLAY_STORE}" rel="noopener">{LOGO_PLAY}<span><small>Disponibile su</small>Google Play</span></a>
</section>"""


def pagina(titolo: str, descrizione: str, canonico: str, corpo: str, extra_head: str = "", immagine: str | None = None) -> str:
    return f"""<!doctype html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titolo)}</title>
<meta name="description" content="{e(descrizione)}">
<link rel="canonical" href="{e(canonico)}">
<link rel="icon" type="image/png" href="../favicon.png">
<meta property="og:type" content="article">
<meta property="og:title" content="{e(titolo)}">
<meta property="og:description" content="{e(descrizione)}">
<meta property="og:url" content="{e(canonico)}">
<meta property="og:image" content="{e(immagine or SITO + "icona-192.png")}">
<link rel="stylesheet" href="../sito.css">
{extra_head}</head>
<body>
<header class="contenitore testata">
  <a class="logo" href="../index.html"><span class="m1">Mangio</span><span class="m2">Avvisato</span></a>
  <nav aria-label="Sezioni"><a href="../richiami/index.html">Richiami</a><a href="{PLAY_STORE}" rel="noopener">Scarica l'app</a></nav>
</header>
<main class="contenitore">
{corpo}
</main>
<footer class="contenitore">
  <p>Dati tratti dal portale del Ministero della Salute e dai siti delle catene di supermercati indicate. MangioAvvisato non è affiliata al Ministero della Salute né ad altri enti. Fa fede esclusivamente la pubblicazione ufficiale.</p>
  <p><a href="../index.html">MangioAvvisato</a> · <a href="../richiami/index.html">Elenco dei richiami</a> · <a href="../privacy.html">Privacy</a></p>
  <p>© 2026 <a href="https://hellogitty01.github.io/Hopthop/" target="_blank" rel="noopener">Hopthop Studio</a></p>
</footer>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Pagina di un richiamo
# ---------------------------------------------------------------------------

def titolo_pagina(item: dict) -> str:
    tipo = "Revoca richiamo" if item.get("tipo") == "revoca" else "Richiamo"
    m = marca(item)
    base = tronca(nome_prodotto(item), 60)
    if m and m.lower() not in base.lower():
        base = f"{base} – {tronca(m, 30)}"
    return f"{tipo}: {base} | MangioAvvisato"


def descrizione_pagina(item: dict) -> str:
    d = item.get("dettagli") or {}
    parti = []
    quando = data_estesa(item.get("data_pubblicazione"))
    if item.get("tipo") == "revoca":
        parti.append(f"Revocato il richiamo di {tronca(nome_prodotto(item), 60)}")
    else:
        parti.append(f"Richiamo di {tronca(nome_prodotto(item), 60)}")
    if marca(item):
        parti[-1] += f" ({marca(item)})"
    if quando:
        parti[-1] += f" del {quando}"
    motivo = pulisci(d.get("motivo_esteso") or item.get("motivo"))
    if motivo and item.get("tipo") != "revoca":
        parti.append(f"Motivo: {frase(motivo)}")
    lotti = d.get("lotti") or []
    if lotti:
        parti.append("Lotti: " + ", ".join(pulisci(l) for l in lotti[:4]))
    testo = ". ".join(parti) + "."
    return testo if len(testo) <= 160 else tronca(testo, 158)


def _riga(etichetta: str, valore) -> str:
    if isinstance(valore, list):
        valore = ", ".join(pulisci(v) for v in valore if pulisci(v))
    valore = pulisci(valore)
    if not valore:
        return ""
    return f"<dt>{e(etichetta)}</dt><dd>{e(valore)}</dd>"


# icona "immagine" generica, per il segnaposto quando il documento non ha foto
ICONA_FOTO = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
              'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
              '<rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="9" cy="9.5" r="1.8"/>'
              '<path d="M21 16l-5-5-8 9"/></svg>')
SENZA_FOTO = "Immagine del prodotto non disponibile"


def miniatura(item: dict, escluse: set[str] | frozenset) -> str | None:
    """Percorso (relativo alla radice del sito) della miniatura da mostrare negli elenchi."""
    voci = foto.da_mostrare(item, escluse)
    if not voci:
        return None
    return voci[0].get("miniatura") or voci[0]["file"]


def galleria(item: dict, escluse: set[str]) -> str:
    voci = foto.da_mostrare(item, escluse)
    if not voci:
        return f'<p class="senza-foto">{ICONA_FOTO}<span>{SENZA_FOTO}</span></p>'
    nome = nome_prodotto(item)
    figure = []
    for n, im in enumerate(voci, start=1):
        alt = f"Foto del prodotto richiamato: {tronca(nome, 90)}" + (f" ({n})" if len(voci) > 1 else "")
        dim = f' width="{int(im["larghezza"])}" height="{int(im["altezza"])}"' if im.get("larghezza") and im.get("altezza") else ""
        figure.append(f'<figure><a href="../{e(im["file"])}"><img src="../{e(im["file"])}" alt="{e(alt)}"{dim} loading="lazy" decoding="async"></a></figure>')
    return (f'<div class="foto">{"".join(figure)}</div>'
            '<p class="tenue">Immagini tratte dal documento ufficiale di richiamo.</p>')


def pagina_richiamo(item: dict, per_id: dict[str, dict], escluse: set[str] | frozenset = frozenset()) -> str:
    d = item.get("dettagli") or {}
    revoca = item.get("tipo") == "revoca"
    canonico = f"{SITO}richiamo/{item['id']}.html"
    quando = data_estesa(item.get("data_pubblicazione"))
    fonti = nomi_fonti(item)

    etichette = []
    if revoca:
        etichette.append('<li class="revoca">Revoca del richiamo</li>')
    elif item.get("categoria_rischio") in RISCHI:
        etichette.append(f"<li>{e(RISCHI[item['categoria_rischio']])}</li>")
    if quando:
        etichette.append(f"<li>{e(quando)}</li>")
    etichette.append(f"<li>Fonte: {e(', '.join(fonti))}</li>")

    righe = "".join([
        _riga("Prodotto", d.get("denominazione_vendita") or nome_prodotto(item)),
        _riga("Marchio", marca(item)),
        _riga("Lotti", d.get("lotti")),
        _riga("Scadenza", d.get("scadenza")),
        _riga("Confezione", d.get("peso_volume")),
        _riga("Operatore", d.get("operatore")),
        _riga("Produttore", d.get("produttore") if d.get("produttore") != d.get("operatore") else ""),
        _riga("Stabilimento", d.get("sede_stabilimento")),
        _riga("Punti vendita", item.get("catene") if item.get("catene") else ""),
    ])

    motivo = frase(d.get("motivo_esteso") or item.get("motivo"))
    avvertenze = frase(d.get("avvertenze"))

    collegamenti = []
    if revoca and item.get("revoca_di") in per_id:
        orig = per_id[item["revoca_di"]]
        collegamenti.append(f'<p>Questa revoca annulla il <a href="{e(orig["id"])}.html">richiamo di {e(nome_prodotto(orig))}</a>.</p>')
    if item.get("revocato_da") in per_id:
        collegamenti.append(
            f'<p><strong>Questo richiamo è stato revocato</strong>'
            f'{" il " + e(data_estesa(item.get("revocato_il"))) if item.get("revocato_il") else ""}: '
            f'<a href="{e(item["revocato_da"])}.html">vedi la revoca</a>.</p>')

    originali = []
    for f in item.get("fonti_dettaglio") or []:
        if f.get("url"):
            originali.append(f'<li><a href="{e(f["url"])}" rel="noopener nofollow">Avviso originale – {e(f.get("nome") or "fonte")}</a></li>')
    if not originali and item.get("url"):
        originali.append(f'<li><a href="{e(item["url"])}" rel="noopener nofollow">Avviso originale sul sito del Ministero della Salute</a></li>')

    solo_catene = item.get("fonti") and "ministero" not in item["fonti"]

    corpo = [
        f'<p class="briciole"><a href="../richiami/index.html">Richiami alimentari</a> › '
        f'<a href="../richiami/{e((item.get("data_pubblicazione") or "")[:7])}.html">{e(nome_mese((item.get("data_pubblicazione") or "2000-01")[:7]))}</a></p>',
        f'<h1>{"Revoca del richiamo: " if revoca else "Richiamo: "}{e(tronca(nome_prodotto(item), 140))}</h1>',
    ]
    if marca(item):
        corpo.append(f'<p class="sotto">{e(marca(item))}</p>')
    corpo.append(f'<ul class="etichette">{"".join(etichette)}</ul>')
    if collegamenti:
        corpo.append('<section class="riquadro">' + "".join(collegamenti) + "</section>")
    if solo_catene:
        corpo.append('<section class="riquadro"><p>Richiamo segnalato da ' + e(", ".join(fonti)) +
                     '. Al momento non risulta ancora pubblicato sul portale del Ministero della Salute.</p></section>')
    if motivo and not revoca:
        corpo.append(f'<section class="riquadro avviso"><h2>Motivo del richiamo</h2><p>{e(motivo)}</p>'
                     + (f'<h2>Cosa fare</h2><p>{e(avvertenze)}</p>' if avvertenze else
                        "<h2>Cosa fare</h2><p>Non consumare il prodotto e riportalo al punto vendita.</p>")
                     + "</section>")
    immagini_html = galleria(item, escluse)
    if righe or immagini_html:
        corpo.append(f'<section class="riquadro"><h2>Come riconoscere il prodotto</h2>{immagini_html}'
                     + (f"<dl>{righe}</dl>" if righe else "") + "</section>")
    corpo.append(RIQUADRO_APP)
    if originali:
        corpo.append(f'<section class="riquadro"><h2>Documenti ufficiali</h2><ul>{"".join(originali)}</ul>'
                     '<p class="tenue">Fa fede esclusivamente la pubblicazione ufficiale. Se hai il prodotto in casa, '
                     'di norma puoi riportarlo al punto vendita per il rimborso o la sostituzione, anche senza scontrino.</p></section>')

    prima = foto.da_mostrare(item, escluse)
    return pagina(titolo_pagina(item), descrizione_pagina(item), canonico, "\n".join(corpo),
                  immagine=SITO + prima[0]["file"] if prima else None)


# ---------------------------------------------------------------------------
# Elenchi
# ---------------------------------------------------------------------------

def voce_elenco(item: dict, prefisso: str = "../", escluse: set[str] | frozenset = frozenset()) -> str:
    info = [data_estesa(item.get("data_pubblicazione"))]
    if marca(item):
        info.append(marca(item))
    if item.get("tipo") == "revoca":
        info.append("Revoca")
    elif item.get("categoria_rischio") in RISCHI:
        info.append(RISCHI[item["categoria_rischio"]])
    link = f'{prefisso}richiamo/{e(item["id"])}.html'
    mini = miniatura(item, escluse)
    if mini:
        quadro = (f'<a class="miniatura" href="{link}" tabindex="-1" aria-hidden="true">'
                  f'<img src="{prefisso}{e(mini)}" alt="" width="56" height="56" loading="lazy" decoding="async"></a>')
    else:
        quadro = f'<span class="miniatura" title="{SENZA_FOTO}">{ICONA_FOTO}</span>'
    return (f'<li>{quadro}<div class="voce"><a href="{link}">{e(tronca(nome_prodotto(item), 110))}</a>'
            f'<span class="info">{e(" · ".join(i for i in info if i))}</span></div></li>')


def elenco_mesi(mesi: list[str]) -> str:
    per_anno = defaultdict(list)
    for m in mesi:
        per_anno[m[:4]].append(m)
    righe = []
    for anno in sorted(per_anno, reverse=True):
        link = " ".join(f'<li><a href="{m}.html">{e(MESI[int(m[5:]) - 1].capitalize())}</a></li>'
                        for m in sorted(per_anno[anno], reverse=True))
        righe.append(f"<h3>{anno}</h3><ul class=\"mesi\">{link}</ul>")
    return "".join(righe)


def ricerca(prefisso: str) -> str:
    return f"""<form class="cerca" role="search" onsubmit="return false">
  <label for="cerca-richiami">Cerca un prodotto o una marca</label>
  <input id="cerca-richiami" type="search" autocomplete="off" placeholder="Es. mozzarella, salame, nome della marca…">
  <p class="stato-ricerca" id="stato-ricerca" aria-live="polite"></p>
  <ul class="elenco" id="risultati-ricerca"></ul>
</form>
<script src="{prefisso}cerca.js" data-base="{prefisso}" defer></script>"""


def pagina_indice(items: list[dict], mesi: list[str], escluse: set[str] | frozenset = frozenset()) -> str:
    corpo = f"""<h1>Richiami alimentari</h1>
<p class="sotto">Gli ultimi richiami e revoche di prodotti alimentari pubblicati dal Ministero della Salute e dalle catene di supermercati.</p>
{ricerca("../")}
<section class="riquadro"><h2>Ultimi richiami</h2><ul class="elenco">{"".join(voce_elenco(i, "../", escluse) for i in items[:ULTIMI_IN_ELENCO])}</ul></section>
{RIQUADRO_APP}
<section class="riquadro"><h2>Archivio per mese</h2>{elenco_mesi(mesi)}</section>"""
    return pagina("Richiami alimentari: elenco aggiornato | MangioAvvisato",
                  "Elenco aggiornato dei richiami di prodotti alimentari pubblicati dal Ministero della Salute e dalle catene di supermercati, con lotti, scadenze e motivi.",
                  f"{SITO}richiami/index.html", corpo)


def pagina_mese(chiave: str, items: list[dict], mesi: list[str], escluse: set[str] | frozenset = frozenset()) -> str:
    nome = nome_mese(chiave)
    corpo = f"""<p class="briciole"><a href="index.html">Richiami alimentari</a> › {e(nome)}</p>
<h1>Richiami alimentari di {e(nome.lower())}</h1>
<p class="sotto">{len(items)} avvisi tra richiami e revoche.</p>
<section class="riquadro"><ul class="elenco">{"".join(voce_elenco(i, "../", escluse) for i in items)}</ul></section>
{RIQUADRO_APP}
<section class="riquadro"><h2>Altri mesi</h2>{elenco_mesi(mesi)}</section>"""
    return pagina(f"Richiami alimentari di {nome.lower()} | MangioAvvisato",
                  f"Tutti i richiami e le revoche di prodotti alimentari di {nome.lower()}: prodotti, marchi, lotti e motivi.",
                  f"{SITO}richiami/{chiave}.html", corpo)


CERCA_JS = r"""(function () {
  var script = document.currentScript, base = script.getAttribute("data-base") || "";
  var campo = document.getElementById("cerca-richiami"), lista = document.getElementById("risultati-ricerca"),
      stato = document.getElementById("stato-ricerca"), dati = null, attesa = null;
  if (!campo) return;
  function norm(t) { return (t || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); }
  function carica(poi) {
    if (dati) return poi();
    stato.textContent = "Carico l'elenco dei richiami…";
    fetch(base + "cerca.json").then(function (r) { return r.json(); }).then(function (d) {
      dati = d.map(function (v) { return { v: v, t: norm(v[1] + " " + v[2]) }; }); poi();
    }).catch(function () { stato.textContent = "Ricerca non disponibile al momento."; });
  }
  var ICONA = __ICONA__;
  function voce(v) {
    var li = document.createElement("li"), a = document.createElement("a"), s = document.createElement("span"),
        testo = document.createElement("div"), quadro;
    var link = base + "richiamo/" + v[0] + ".html";
    if (v[5]) {
      quadro = document.createElement("a"); quadro.href = link; quadro.tabIndex = -1; quadro.setAttribute("aria-hidden", "true");
      var img = document.createElement("img"); img.src = base + v[5]; img.alt = ""; img.width = 56; img.height = 56; img.loading = "lazy";
      quadro.appendChild(img);
    } else {
      quadro = document.createElement("span"); quadro.title = "Immagine del prodotto non disponibile";
      quadro.innerHTML = ICONA;
    }
    quadro.className = "miniatura";
    a.href = link; a.textContent = v[1];
    s.className = "info"; s.textContent = [v[3], v[2], v[4] === "revoca" ? "Revoca" : ""].filter(Boolean).join(" · ");
    testo.className = "voce"; testo.appendChild(a); testo.appendChild(s);
    li.appendChild(quadro); li.appendChild(testo); return li;
  }
  function cerca() {
    var q = norm(campo.value).split(/\s+/).filter(function (p) { return p.length > 1; });
    lista.textContent = "";
    var ultimi = document.getElementById("ultimi-elenco");
    if (ultimi) ultimi.hidden = q.length > 0;
    if (!q.length) { stato.textContent = ""; return; }
    var trovati = dati.filter(function (d) { return q.every(function (p) { return d.t.indexOf(p) >= 0; }); });
    trovati.slice(0, 30).forEach(function (d) { lista.appendChild(voce(d.v)); });
    stato.textContent = trovati.length === 0 ? "Nessun richiamo trovato." :
      trovati.length > 30 ? "Primi 30 di " + trovati.length + " richiami trovati: aggiungi una parola per restringere." :
      trovati.length + (trovati.length === 1 ? " richiamo trovato." : " richiami trovati.");
  }
  campo.addEventListener("input", function () { clearTimeout(attesa); attesa = setTimeout(function () { carica(cerca); }, 200); });
  campo.addEventListener("focus", function () { carica(function () { if (campo.value) cerca(); else stato.textContent = ""; }); });
})();
"""


def sezione_home(items: list[dict], escluse: set[str] | frozenset = frozenset()) -> str:
    ultimi = [i for i in items if i.get("tipo") != "revoca"][:8]
    return f"""<section class="contenitore" aria-labelledby="ultimi-richiami">
    <h2 id="ultimi-richiami">Ultimi richiami</h2>
    {ricerca("")}
    <ul class="elenco" id="ultimi-elenco">{"".join(voce_elenco(i, "", escluse) for i in ultimi)}</ul>
    <a class="tutti" href="richiami/index.html">Vedi tutti i richiami e l'archivio per mese →</a>
  </section>"""


# ---------------------------------------------------------------------------
# Generazione
# ---------------------------------------------------------------------------

def genera_sito(items: list[dict], out_dir: Path, oggi: str) -> int:
    """Scrive le pagine in out_dir; restituisce il numero di pagine di richiamo."""
    per_id = {i["id"]: i for i in items}
    per_mese: dict[str, list[dict]] = defaultdict(list)
    for i in items:
        if (i.get("data_pubblicazione") or "")[:7]:
            per_mese[i["data_pubblicazione"][:7]].append(i)
    mesi = sorted(per_mese, reverse=True)

    escluse = foto.impronte_ripetute(items)
    (out_dir / "sito.css").write_text(STILE.strip() + "\n", encoding="utf-8")
    (out_dir / "cerca.js").write_text(CERCA_JS.replace("__ICONA__", json.dumps(ICONA_FOTO)), encoding="utf-8")
    indice_ricerca = [[i["id"], tronca(nome_prodotto(i), 120), marca(i), data_estesa(i.get("data_pubblicazione")), i.get("tipo"),
                       miniatura(i, escluse) or ""]
                      for i in items]
    (out_dir / "cerca.json").write_text(json.dumps(indice_ricerca, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    home = out_dir / "index.html"
    if home.exists():
        testo = home.read_text(encoding="utf-8")
        segnaposto = re.search(r"<!-- ULTIMI-RICHIAMI[^>]*-->", testo)
        if segnaposto:
            home.write_text(testo[:segnaposto.start()] + sezione_home(items, escluse) + testo[segnaposto.end():], encoding="utf-8")
    cartella = out_dir / "richiamo"
    cartella.mkdir(parents=True, exist_ok=True)
    for i in items:
        (cartella / f"{i['id']}.html").write_text(pagina_richiamo(i, per_id, escluse), encoding="utf-8")

    elenchi = out_dir / "richiami"
    elenchi.mkdir(parents=True, exist_ok=True)
    (elenchi / "index.html").write_text(pagina_indice(items, mesi, escluse), encoding="utf-8")
    for m in mesi:
        (elenchi / f"{m}.html").write_text(pagina_mese(m, per_mese[m], mesi, escluse), encoding="utf-8")

    url = [(SITO, oggi), (f"{SITO}richiami/index.html", oggi)]
    url += [(f"{SITO}richiami/{m}.html", max(x.get("data_pubblicazione") or "" for x in per_mese[m])[:10] or oggi) for m in mesi]
    url += [(f"{SITO}richiamo/{i['id']}.html", (i.get("revocato_il") or i.get("data_pubblicazione") or oggi)[:10]) for i in items]
    righe = "".join(f"<url><loc>{e(u)}</loc><lastmod>{d}</lastmod></url>\n" for u, d in url)
    (out_dir / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + righe + "</urlset>\n",
        encoding="utf-8")
    (out_dir / "robots.txt").write_text(
        # Su un sito di progetto GitHub Pages Google legge solo il robots.txt
        # della radice del dominio: questo serve solo a indicare la sitemap.
        f"User-agent: *\nAllow: /\nSitemap: {SITO}sitemap.xml\n", encoding="utf-8")
    return len(items)
