"""Rapporto annuale sui richiami alimentari: una pagina per anno, dal 2017.

Pagine generate a ogni pubblicazione dall'archivio (rapporto/<anno>.html e
rapporto/index.html), con il confronto con l'anno prima. L'anno in corso si
confronta con lo stesso periodo dell'anno precedente e si aggiorna da solo.

I grafici sono HTML e CSS, senza librerie: leggeri, leggibili anche senza
JavaScript e indicizzabili. Ogni grafico ha accanto la sua tabella dei dati.
I testi sono costruiti dai numeri: niente frasi scritte a mano che possano
diventare false quando i dati cambiano.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

PRIMO_ANNO = 2017       # primo anno dell'archivio: senza confronto con l'anno prima
MESI_BREVI = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"]
GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
EPISODIO_MIN = 8          # richiami dello stesso marchio vicini nel tempo per fare un "caso"
EPISODIO_PAUSA = 14       # giorni senza richiami che chiudono un caso

# Pericolo preciso, dal motivo esteso del modello (dove c'è). L'ordine conta:
# vince la prima voce che corrisponde.
PERICOLI = [
    ("Listeria", r"listeri"),
    ("Salmonella", r"salmonell"),
    ("Escherichia coli (STEC)", r"\bcoli\b|\bstec\b|\bvtec\b"),
    ("Bacillus cereus e cereulide", r"cereus|cereulide"),
    ("Botulino", r"botulin"),
    ("Norovirus ed epatite A", r"norovirus|epatite"),
    ("Aflatossine e ocratossina", r"aflatossin|ocratossin"),
    ("Altre micotossine", r"fumonisin|deossinivalenol|zearalenon|patulin|alcaloid|micotossin"),
    ("Ossido di etilene", r"ossido di etilene|2-cloroetanolo"),
    ("Residui di pesticidi", r"pestic|clorpirifo|fitosanit|residui di"),
    ("Metalli pesanti", r"mercurio|piombo|cadmio|arsenic"),
    ("Istamina", r"istamin"),
    ("Corpi estranei", r"vetro|metall|plastic|corp[oi] estrane|frammenti"),
    ("Allergeni non dichiarati", r"allerg|glutine|non dichiarat"),
    ("Migrazione dai materiali a contatto", r"migrazion|contatto con gli alimenti"),
]

ALLERGENI = [
    ("Solfiti", r"solfit|anidride solforosa"),
    ("Glutine", r"glutine|frumento|\bgrano\b"),
    ("Latte", r"\blatte\b|lattosio|caseina"),
    ("Frutta a guscio", r"guscio|nocciol|mandorl|\bnoci\b|pistacch|anacard"),
    ("Arachidi", r"arachid"),
    ("Soia", r"\bsoia\b"),
    ("Uova", r"\buov"),
    ("Senape", r"senape"),
    ("Sedano", r"sedano"),
    ("Sesamo", r"sesamo"),
    ("Pesce, crostacei e molluschi", r"crostac|mollusch|\bpesce\b"),
]

# Tipo di prodotto, dal nome. Approssimativo: lo dice anche la pagina.
PRODOTTI = [
    ("Carne e salumi", r"salam|prosciut|wurst|salsicc|mortadell|\bcarne|pollo|tacchin|bresaol|speck|\bcoppa|pancett|hamburger|kebab|cotechin|salum"),
    ("Latte e formaggi", r"formagg|mozzarell|\blatte\b|yogurt|ricotta|gorgonzol|stracchin|\bburro|panna|pecorin|parmigian|\bgrana\b|caciott|crescenz|taleggio|brie|mascarpone|burrat|scamorz"),
    ("Pesce e molluschi", r"\bpesce|salmon|tonno|cozz|vongol|ostric|gamber|sgombr|\balici|acciugh|merluzz|baccal|calamar|seppi|polpo|mollusch|surimi|sardin"),
    ("Frutta secca e semi", r"nocciol|mandorl|pistacch|\bnoci\b|anacard|arachid|semi di|sesamo|frutta secca|\bchia\b"),
    ("Cereali, pasta e prodotti da forno", r"\bpasta\b|farin|\briso\b|\bpane\b|biscott|cracker|grissin|cereali|tortellin|raviol|gnocch|piadin|focacc|pizza|crostat|\btorta|merendin|panettone|pandoro|brioche|cornett|wafer|bulgur|quinoa|cous ?cous|\bmais\b|\borzo\b|avena|farro"),
    ("Dolci, cioccolato e confetture", r"cioccolat|dolc|caramell|gelat|\bcrema\b|torron|confettur|marmellat|\bmiele|barrett|cacao|pralin"),
    ("Frutta e verdura", r"insalat|verdur|frutt|pomodor|funghi|spinac|zucchin|melanz|carciof|legum|fagiol|\bceci\b|lenticch|olive|capperi|\bmel[ae]\b|fragol|mirtill|lampon|datter|germogli|aglio"),
    ("Spezie, erbe e integratori", r"spezi|\bpepe\b|curcuma|paprika|peperoncin|origano|zenzero|cannella|curry|integrator|capsul|compresse|tisan"),
    ("Bevande", r"\bacqua\b|bevand|succo|\bvino\b|birra|liquor|caffè|caffe|drink|bibita"),
]

NOMI_CATEGORIE = {"microbiologico": "Microbiologico", "chimico": "Chimico", "fisico": "Corpi estranei",
                  "allergeni": "Allergeni", "altro": "Altro"}

STILE = """
.rapporto { --c-ora:#E8590C; --c-prima:#3A86B8; --griglia:#EFE3D7; }
.rapporto .apertura { padding:1.6rem 0 .4rem; }
.rapporto .occhiello { text-transform:uppercase; letter-spacing:.12em; font-size:.78rem; font-weight:800; color:var(--accento); margin:0; }
.rapporto h1 { font-size:clamp(2rem, 6vw, 3.1rem); line-height:1.05; margin:.35rem 0 .6rem; }
.rapporto .parziale { display:inline-block; background:#FDECE6; border:1px solid #F3C3B2; color:#8A2E12; font-weight:800; font-size:.88rem; border-radius:999px; padding:.2rem .8rem; margin:0 0 .8rem; }
.rapporto .catenaccio { font-size:1.2rem; line-height:1.5; color:var(--testo); margin:0 0 .5rem; max-width:40rem; }
.rapporto .periodo { color:var(--tenue); font-size:.92rem; margin:0 0 1.5rem; }
.rapporto .cifre { display:grid; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); gap:.75rem; margin:0 0 2.25rem; }
.rapporto .cifra { background:var(--superficie); border:1px solid var(--linea); border-radius:16px; padding:1rem 1.1rem; }
.rapporto .cifra .val { display:block; font-size:2.3rem; font-weight:800; letter-spacing:-.03em; line-height:1.05; }
.rapporto .cifra .eti { display:block; font-weight:600; margin-top:.2rem; }
.rapporto .cifra .delta { display:block; color:var(--tenue); font-size:.88rem; margin-top:.15rem; }
.rapporto .cifra.forte { background:#2A100F; border-color:#2A100F; color:#FFF8EC; }
.rapporto .cifra.forte .delta { color:#F3D9C6; }
.rapporto section.capitolo { margin:0 0 2.5rem; }
.rapporto .num-cap { font-weight:800; color:var(--accento); font-size:.85rem; letter-spacing:.1em; }
.rapporto h2 { font-size:clamp(1.35rem, 3.4vw, 1.75rem); line-height:1.2; letter-spacing:-.015em; margin:.15rem 0 .6rem; }
.rapporto .testo p { margin:0 0 .8rem; max-width:42rem; }
.rapporto .grafico { background:var(--superficie); border:1px solid var(--linea); border-radius:16px; padding:1.1rem 1.15rem .9rem; margin:1rem 0 .4rem; position:relative; }
.rapporto .grafico h3 { font-size:1rem; margin:0 0 .15rem; }
.rapporto .grafico .nota { color:var(--tenue); font-size:.85rem; margin:0 0 .8rem; }
.rapporto .legenda { display:flex; gap:1.1rem; flex-wrap:wrap; font-size:.85rem; color:var(--tenue); margin:0 0 .7rem; padding:0; list-style:none; }
.rapporto .legenda li { display:flex; align-items:center; gap:.4rem; }
.rapporto .legenda i { width:12px; height:12px; border-radius:3px; display:inline-block; }
.rapporto .legenda i.ora, .rapporto .bh.ora { background:var(--c-ora); } .rapporto .legenda i.prima, .rapporto .bh.prima { background:var(--c-prima); }
/* colonne mensili */
.rapporto .colonne { display:grid; grid-template-columns:2.2rem repeat(12, minmax(0, 1fr)); gap:0 4px; height:220px; position:relative; }
.rapporto .asse-y { position:relative; font-size:.75rem; color:var(--tenue); }
.rapporto .asse-y span { position:absolute; right:.35rem; transform:translateY(50%); }
.rapporto .righe-griglia { position:absolute; left:2.2rem; right:0; top:0; bottom:0; pointer-events:none; }
.rapporto .righe-griglia span { position:absolute; left:0; right:0; border-top:1px solid var(--griglia); }
.rapporto .mese { display:flex; align-items:flex-end; justify-content:center; gap:2px; position:relative; z-index:1; }
.rapporto .mese .b { width:min(42%, 16px); border-radius:4px 4px 0 0; min-height:2px; position:relative; }
.rapporto .mese .b.ora { background:var(--c-ora); } .rapporto .mese .b.prima { background:var(--c-prima); }
.rapporto .mese .b:hover, .rapporto .mese .b:focus { filter:brightness(.88); outline:none; }
.rapporto .etichette-mesi { display:grid; grid-template-columns:2.2rem repeat(12, minmax(0, 1fr)); gap:0 4px; font-size:.75rem; color:var(--tenue); text-align:center; border-top:1px solid #D9C7B8; padding-top:.3rem; }
.rapporto .picco { position:absolute; bottom:100%; left:50%; transform:translate(-50%, -4px); font-size:.72rem; font-weight:800; color:var(--testo); white-space:nowrap; }
.rapporto .annotazione { font-size:.85rem; color:var(--testo); background:var(--pesca); border-radius:10px; padding:.5rem .75rem; margin:.8rem 0 0; }
/* barre orizzontali */
.rapporto .barre { display:grid; grid-template-columns:minmax(7rem, 13rem) minmax(0, 1fr); gap:.55rem .8rem; align-items:center; }
.rapporto .barre .nome { font-size:.92rem; font-weight:600; line-height:1.25; }
.rapporto .barre .traccia { display:flex; flex-direction:column; gap:3px; }
.rapporto .barre .riga { display:flex; align-items:center; gap:.45rem; }
.rapporto .barre .bh { height:14px; border-radius:0 4px 4px 0; min-width:2px; }
.rapporto .barre .bh.prima { height:7px; }
.rapporto .barre .v { font-size:.85rem; font-weight:800; font-variant-numeric:tabular-nums; }
.rapporto .barre .vp { font-weight:600; color:var(--tenue); font-size:.78rem; font-variant-numeric:tabular-nums; }
@media (max-width:560px) { .rapporto .barre { grid-template-columns:1fr; gap:.1rem; } .rapporto .barre .traccia { margin-bottom:.55rem; } }
/* giorni */
.rapporto .giorni { display:grid; grid-template-columns:repeat(7, minmax(0, 1fr)); gap:6px; align-items:end; height:150px; }
.rapporto .giorni .g { display:flex; flex-direction:column; justify-content:flex-end; align-items:center; height:100%; }
.rapporto .giorni .b { width:min(70%, 24px); border-radius:4px 4px 0 0; background:#E9D5C4; min-height:2px; }
.rapporto .giorni .g.max .b { background:var(--c-ora); }
.rapporto .giorni .q { font-size:.78rem; font-weight:800; margin-bottom:.2rem; }
.rapporto .giorni-eti { display:grid; grid-template-columns:repeat(7, minmax(0, 1fr)); gap:6px; font-size:.75rem; color:var(--tenue); text-align:center; border-top:1px solid #D9C7B8; padding-top:.3rem; }
/* casi */
.rapporto .casi { display:grid; grid-template-columns:repeat(auto-fit, minmax(230px, 1fr)); gap:.75rem; margin:1rem 0 .4rem; }
.rapporto .caso { background:var(--superficie); border:1px solid var(--linea); border-radius:16px; padding:1rem 1.1rem; }
.rapporto .caso .n { font-size:2rem; font-weight:800; letter-spacing:-.03em; line-height:1; color:var(--c-ora); }
.rapporto .caso .n small { font-size:.9rem; color:var(--tenue); font-weight:600; letter-spacing:0; }
.rapporto .caso h3 { font-size:1.02rem; margin:.45rem 0 .2rem; line-height:1.25; }
.rapporto .caso p { margin:0; color:var(--tenue); font-size:.88rem; line-height:1.45; }
.rapporto .caso summary { list-style:none; cursor:pointer; }
.rapporto .caso summary::-webkit-details-marker { display:none; }
.rapporto .caso .apri { display:inline-block; margin-top:.55rem; font-weight:600; font-size:.9rem; color:var(--accento); text-decoration:underline; text-underline-offset:.18em; }
.rapporto .caso .apri::after { content:" ▾"; text-decoration:none; display:inline-block; margin-left:.2rem; }
.rapporto .caso[open] { grid-column:1 / -1; }
.rapporto .caso[open] .apri::after { content:" ▴"; }
.rapporto .caso[open] .apri { font-size:0; } .rapporto .caso[open] .apri::before { content:"Chiudi l'elenco"; font-size:.9rem; }
.rapporto .caso summary:hover .n, .rapporto .caso summary:focus-visible .n { text-decoration:underline; text-underline-offset:.12em; }
.rapporto .caso ul { margin:.8rem 0 0; padding:.8rem 0 0 1.1rem; border-top:1px solid var(--linea); columns:2 18rem; column-gap:2rem; font-size:.9rem; }
.rapporto .caso li { margin:0 0 .3rem; break-inside:avoid; }
.rapporto .caso li span { color:var(--tenue); font-size:.82rem; }
/* allergeni */
.rapporto .gettoni { display:flex; flex-wrap:wrap; gap:.5rem; margin:.4rem 0 0; padding:0; list-style:none; }
.rapporto .gettoni li { background:var(--superficie); border:1px solid var(--linea); border-radius:999px; padding:.3rem .85rem; font-weight:600; font-size:.92rem; }
.rapporto .gettoni b { color:var(--accento); margin-left:.3rem; }
/* tabelle e varie */
.rapporto details.dati { margin:.5rem 0 0; font-size:.88rem; }
.rapporto details.dati summary { cursor:pointer; color:var(--accento); font-weight:600; }
.rapporto table { border-collapse:collapse; width:100%; margin:.5rem 0 0; font-variant-numeric:tabular-nums; }
.rapporto th, .rapporto td { text-align:left; padding:.3rem .5rem; border-bottom:1px solid var(--linea); }
.rapporto td.n, .rapporto th.n { text-align:right; }
.rapporto .metodo { font-size:.9rem; color:var(--tenue); }
.rapporto .metodo h2 { font-size:1.15rem; color:var(--testo); }
.rapporto .altri-anni { display:flex; gap:.6rem; flex-wrap:wrap; margin:0 0 1rem; }
.rapporto .altri-anni a { border:1px solid var(--linea); border-radius:999px; padding:.2rem .8rem; text-decoration:none; font-weight:600; background:var(--superficie); }
.rapporto .altri-anni a[aria-current] { background:#2A100F; color:#FFF8EC; border-color:#2A100F; }
.rapporto .storia { display:grid; gap:6px; align-items:end; height:190px; }
.rapporto .storia .g { display:flex; flex-direction:column; justify-content:flex-end; align-items:center; height:100%; }
.rapporto .storia .b { width:min(70%, 24px); border-radius:4px 4px 0 0; background:var(--c-ora); min-height:2px; }
.rapporto .storia .g.parz .b { background:repeating-linear-gradient(135deg, var(--c-ora) 0 3px, #F7C9AE 3px 6px); }
.rapporto .storia .q { font-size:.75rem; font-weight:800; margin-bottom:.2rem; }
.rapporto .storia-eti { display:grid; gap:6px; font-size:.72rem; color:var(--tenue); text-align:center; border-top:1px solid #D9C7B8; padding-top:.3rem; }
.rapporto .anni { display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:.75rem; margin:1.5rem 0 0; }
.rapporto .anno { display:flex; flex-direction:column; background:var(--superficie); border:1px solid var(--linea); border-radius:16px; padding:1.1rem 1.2rem; text-decoration:none; color:var(--testo); }
.rapporto .anno:hover { border-color:var(--accento); }
.rapporto .anno .tit { font-weight:800; font-size:1.25rem; color:var(--accento); }
.rapporto .anno .val { font-weight:800; font-size:2.3rem; letter-spacing:-.03em; line-height:1.05; margin-top:.4rem; }
.rapporto .anno .eti { font-weight:600; }
.rapporto .anno .stato { color:var(--tenue); font-size:.88rem; margin-top:.3rem; }
.rapporto .riquadro-catene { background:var(--pesca); border:1px solid var(--linea); border-radius:16px; padding:1.1rem 1.25rem; margin:-1rem 0 2.25rem; }
.rapporto .riquadro-catene h2 { font-size:1.1rem; margin:0 0 .4rem; }
.rapporto .riquadro-catene p { margin:0 0 .6rem; font-size:.95rem; max-width:44rem; }
.rapporto .riquadro-catene ul { margin:0; padding-left:1.1rem; columns:2 18rem; column-gap:2rem; font-size:.92rem; }
.rapporto .riquadro-catene li { margin:0 0 .3rem; break-inside:avoid; }
.rapporto .riquadro-catene li span { color:var(--tenue); font-size:.85rem; }
.rapporto .scarica { margin:-.6rem 0 1.5rem; }
.rapporto .scarica a { display:inline-flex; align-items:center; gap:.45rem; font-weight:700; font-size:.92rem; text-decoration:none; border:1px solid var(--linea); background:var(--superficie); border-radius:999px; padding:.35rem .95rem; }
.rapporto .scarica a::before { content:"↓"; font-weight:800; }
.rapporto .scarica a:hover { border-color:var(--accento); }
@media print {
  @page { size:A4; margin:14mm 14mm 16mm; }
  html, body { background:#fff !important; }
  body { font-size:10.5pt; }
  .testata nav, footer, .riquadro.app, .altri-anni, .briciole, .scarica, details.dati, .caso .apri, .suggerimento { display:none !important; }
  .testata { border:0 !important; padding-bottom:0 !important; }
  .rapporto .grafico, .rapporto .caso, .rapporto .cifra, .rapporto .anno, figure { break-inside:avoid; }
  .rapporto .riquadro-catene { margin-top:0; }
  .rapporto .num-cap { display:block; }
  .rapporto h2, .rapporto h3, .rapporto .num-cap { break-after:avoid; }
  .rapporto section.capitolo { margin-bottom:1.4rem; }
  .rapporto .caso ul { display:none; }
  .rapporto a { color:inherit; text-decoration:none; }
  * { -webkit-print-color-adjust:exact; print-color-adjust:exact; }
}
.rapporto .suggerimento { position:fixed; z-index:10; background:#2A100F; color:#FFF8EC; font-size:.82rem; padding:.35rem .6rem; border-radius:8px; pointer-events:none; white-space:nowrap; }
"""

# Etichetta che segue il puntatore (o il dito) sulle barre con data-s.
SCRIPT = """<script>
(function () {
  var s = null;
  function mostra(ev) {
    var t = ev.target.closest('[data-s]');
    if (!t) { if (s) s.hidden = true; return; }
    if (!s) { s = document.createElement('div'); s.className = 'suggerimento'; document.body.appendChild(s); }
    s.textContent = t.getAttribute('data-s'); s.hidden = false;
    var r = t.getBoundingClientRect();
    s.style.left = Math.max(8, Math.min(window.innerWidth - s.offsetWidth - 8, r.left + r.width / 2 - s.offsetWidth / 2)) + 'px';
    s.style.top = Math.max(8, r.top - s.offsetHeight - 6) + 'px';
  }
  document.addEventListener('pointerover', mostra);
  document.addEventListener('focusin', mostra);
  window.addEventListener('scroll', function () { if (s) s.hidden = true; }, { passive: true });
})();
</script>"""


# ---------------------------------------------------------------------------
# Dati
# ---------------------------------------------------------------------------

def _testo_motivo(item: dict) -> str:
    d = item.get("dettagli") or {}
    return " ".join(str(v) for v in (item.get("motivo"), d.get("motivo_esteso")) if v).lower()


def _ha_motivo_preciso(item: dict) -> bool:
    return bool((item.get("dettagli") or {}).get("motivo_esteso"))


def pericolo(item: dict) -> str | None:
    t = _testo_motivo(item)
    return next((nome for nome, p in PERICOLI if re.search(p, t)), None)


def tipo_prodotto(item: dict) -> str | None:
    t = " ".join(str(v) for v in (item.get("denominazione"), item.get("titolo")) if v).lower()
    return next((nome for nome, p in PRODOTTI if re.search(p, t)), None)


def _chiave_marchio(item: dict) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (item.get("marca") or "").lower()).strip()


def casi(richiami: list[dict]) -> list[dict]:
    """Gruppi di richiami dello stesso marchio a pochi giorni l'uno dall'altro."""
    per_marchio: dict[str, list[dict]] = defaultdict(list)
    for i in richiami:
        if _chiave_marchio(i):
            per_marchio[_chiave_marchio(i)].append(i)
    trovati = []
    for gruppo in per_marchio.values():
        gruppo.sort(key=lambda i: i["data_pubblicazione"])
        corrente: list[dict] = []
        for i in gruppo:
            if corrente and (date.fromisoformat(i["data_pubblicazione"][:10])
                             - date.fromisoformat(corrente[-1]["data_pubblicazione"][:10])).days > EPISODIO_PAUSA:
                trovati.append(corrente)
                corrente = []
            corrente.append(i)
        trovati.append(corrente)
    risultato = []
    for g in trovati:
        if len(g) < EPISODIO_MIN:
            continue
        pericoli = Counter(p for p in map(pericolo, g) if p)
        categorie = Counter(i.get("categoria_rischio") or "altro" for i in g)
        risultato.append({
            "marca": Counter(i["marca"].strip() for i in g).most_common(1)[0][0],
            "n": len(g), "dal": g[0]["data_pubblicazione"][:10], "al": g[-1]["data_pubblicazione"][:10],
            "pericolo": pericoli.most_common(1)[0][0] if pericoli else None,
            "categoria": categorie.most_common(1)[0][0],
            "ids": [i["id"] for i in g],
            "voci": [(i["id"], _nome(i), i["data_pubblicazione"][:10]) for i in g],
        })
    return sorted(risultato, key=lambda c: (-c["n"], c["dal"]))


def _nome(item: dict) -> str:
    from .pagine import nome_prodotto
    return nome_prodotto(item)


def del_ministero(item: dict) -> bool:
    """Pubblicato dal Ministero (anche se segnalato pure da una catena). I rapporti
    contano solo questi, così gli anni sono confrontabili: gli avvisi delle catene
    ci sono solo da settembre 2026 e si mostrano a parte."""
    fonti = item.get("fonti")
    return not fonti or "ministero" in fonti


def statistiche(items: list[dict], anno: int, fino_al: str | None = None) -> dict:
    """Numeri di un anno; con fino_al ("MM-GG") solo fino a quel giorno."""
    def nel_periodo(i: dict) -> bool:
        d = i.get("data_pubblicazione") or ""
        return d[:4] == str(anno) and (fino_al is None or d[5:10] <= fino_al)

    nell_anno = [i for i in items if nel_periodo(i)]
    tutti = [i for i in nell_anno if del_ministero(i)]
    ric = [i for i in tutti if i.get("tipo") != "revoca"]
    solo_catene = sorted((i for i in nell_anno if not del_ministero(i) and i.get("tipo") != "revoca"),
                         key=lambda i: i["data_pubblicazione"], reverse=True)
    precisi = [i for i in ric if _ha_motivo_preciso(i)]
    allergeni = Counter()
    for i in ric:
        if i.get("categoria_rischio") == "allergeni":
            t = _testo_motivo(i)
            allergeni.update(nome for nome, p in ALLERGENI if re.search(p, t))
    con_sede = [i for i in ric if (i.get("dettagli") or {}).get("sede_stabilimento")]
    return {
        "anno": anno,
        "richiami": ric,
        "n": len(ric),
        "revoche": sum(1 for i in tutti if i.get("tipo") == "revoca"),
        "mesi": Counter(int(i["data_pubblicazione"][5:7]) for i in ric),
        "categorie": Counter(i.get("categoria_rischio") or "altro" for i in ric),
        "pericoli": Counter(p for p in map(pericolo, precisi) if p),
        "con_motivo_preciso": len(precisi),
        "allergeni": allergeni,
        "prodotti": Counter(p for p in map(tipo_prodotto, ric) if p),
        "con_prodotto": sum(1 for i in ric if tipo_prodotto(i)),
        "giorni": Counter(date.fromisoformat(i["data_pubblicazione"][:10]).weekday() for i in ric),
        "con_sede": len(con_sede),
        "esteri": sum(1 for i in con_sede if _estero(i["dettagli"]["sede_stabilimento"])),
        "catene": sum(1 for i in ric if any(f != "ministero" for f in i.get("fonti") or [])),
        "casi": casi(ric),
        "solo_catene": solo_catene,
    }


_PAESI = re.compile(
    r"\b(germania|francia|spagna|polonia|turchia|cina|india|belgio|olanda|paesi bassi|austria|grecia|romania|"
    r"regno unito|stati uniti|usa|egitto|iran|vietnam|thailandia|brasile|argentina|marocco|tunisia|portogallo|"
    r"ungheria|repubblica ceca|svizzera|danimarca|irlanda|bulgaria|slovenia|croazia|serbia|pakistan|sri lanka|"
    r"indonesia|corea|giappone|germany|france|spain|poland|turkey|china|belgium|netherlands|greece)\b", re.I)


def _estero(sede: str) -> bool:
    return bool(_PAESI.search(sede))


# ---------------------------------------------------------------------------
# Pezzi di pagina
# ---------------------------------------------------------------------------

def _e(t) -> str:
    from .pagine import e
    return e(t)


def _num(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _dec(x: float) -> str:
    return f"{x:.1f}".replace(".", ",").replace(",0", "")


def _il_perc(a: int, b: int) -> str:
    """«il 35%», ma «l'11%», «l'8%», «l'80%»."""
    p = _perc(a, b)
    return ("l'" if p[:1] == "8" or p in ("1%", "11%") or p.startswith("18%") else "il ") + p


def _perc(a: int, b: int) -> str:
    return f"{round(a * 100 / b)}%" if b else "–"


def _variazione(ora: int, prima: int) -> str:
    if not prima:
        return ""
    v = round((ora - prima) * 100 / prima)
    return f"+{v}%" if v > 0 else (f"{v}%".replace("-", "−") if v < 0 else "invariato")


def _data(iso: str) -> str:
    from .pagine import data_estesa
    return data_estesa(iso)


def _giorno_mese(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    from .pagine import MESI
    return f"{d.day} {MESI[d.month - 1]}"


def _scala(massimo: int) -> tuple[int, list[int]]:
    """Tetto dell'asse e tacche tonde."""
    for passo in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000):
        if massimo / passo <= 5:
            tetto = -(-max(massimo, 1) // passo) * passo
            return tetto, list(range(0, tetto + 1, passo))
    return massimo, [0, massimo]


def grafico_mesi(ora: dict, prima: dict, ultimo_mese: int, picco: tuple[int, str] | None) -> str:
    confronto = prima["n"] > 0
    massimo = max([*ora["mesi"].values(), *(prima["mesi"].values() if confronto else []), 1])
    tetto, tacche = _scala(massimo)
    from .pagine import MESI
    asse = "".join(f'<span style="bottom:{t * 100 / tetto:.2f}%">{t}</span>' for t in tacche)
    righe = "".join(f'<span style="bottom:{t * 100 / tetto:.2f}%"></span>' for t in tacche)
    colonne = []
    for m in range(1, 13):
        a, b = prima["mesi"].get(m, 0), ora["mesi"].get(m, 0)
        barra_ora = ""
        if m <= ultimo_mese:
            etichetta = f'<span class="picco">{b}</span>' if picco and picco[0] == m else ""
            barra_ora = (f'<span class="b ora" tabindex="0" style="height:{b * 100 / tetto:.2f}%" '
                         f'data-s="{MESI[m - 1].capitalize()} {ora["anno"]}: {b} richiami">{etichetta}</span>')
        barra_prima = (f'<span class="b prima" tabindex="0" style="height:{a * 100 / tetto:.2f}%" '
                       f'data-s="{MESI[m - 1].capitalize()} {prima["anno"]}: {a} richiami"></span>' if confronto else "")
        colonne.append(f'<div class="mese">{barra_prima}{barra_ora}</div>')
    mesi_prima = prima["mesi"]
    tabella = "".join(
        f'<tr><td>{MESI[m - 1].capitalize()}</td>{f"<td class=n>{mesi_prima.get(m, 0)}</td>" if confronto else ""}'
        f'<td class="n">{ora["mesi"].get(m, 0) if m <= ultimo_mese else "–"}</td></tr>' for m in range(1, 13))
    annotazione = f'<p class="annotazione">{picco[1]}</p>' if picco and picco[1] else ""
    return f"""<figure class="grafico" aria-labelledby="g-mesi">
  <h3 id="g-mesi">Richiami pubblicati ogni mese</h3>
  {f'<ul class="legenda"><li><i class="prima"></i>{prima["anno"]}</li><li><i class="ora"></i>{ora["anno"]}</li></ul>' if confronto else ""}
  <div class="colonne"><div class="asse-y">{asse}</div><div class="righe-griglia">{righe}</div>{"".join(colonne)}</div>
  <div class="etichette-mesi"><span></span>{"".join(f"<span>{x}</span>" for x in MESI_BREVI)}</div>
  {annotazione}
  <details class="dati"><summary>Dati in tabella</summary><table><thead><tr><th>Mese</th>{f'<th class="n">{prima["anno"]}</th>' if confronto else ""}<th class="n">{ora["anno"]}</th></tr></thead><tbody>{tabella}</tbody></table></details>
</figure>"""


def grafico_barre(titolo: str, nota: str, righe: list[tuple[str, int, int | None]], anni: tuple[int, int] | None) -> str:
    """Barre orizzontali: anno in corso (spessa) e, se c'è, anno prima (sottile)."""
    massimo = max([v for _, a, b in righe for v in (a, b or 0)] + [1])
    corpo = []
    for nome, a, b in righe:
        prima = ""
        if anni and b is not None:
            prima = (f'<span class="riga"><span class="bh prima" style="width:{b * 100 / massimo:.2f}%" '
                     f'data-s="{_e(nome)} · {anni[0]}: {b}"></span><span class="vp">{b}</span></span>')
        anno = f" · {anni[1]}" if anni else ""
        corpo.append(
            f'<span class="nome">{_e(nome)}</span><span class="traccia">'
            f'<span class="riga"><span class="bh ora" style="width:{a * 100 / massimo:.2f}%" '
            f'data-s="{_e(nome)}{anno}: {a}"></span><span class="v">{a}</span></span>{prima}</span>')
    legenda = (f'<ul class="legenda"><li><i class="ora"></i>{anni[1]}</li><li><i class="prima"></i>{anni[0]}</li></ul>'
               if anni else "")
    intest = f'<th class="n">{anni[1]}</th><th class="n">{anni[0]}</th>' if anni else '<th class="n">Richiami</th>'
    tabella = "".join(
        f'<tr><td>{_e(n)}</td><td class="n">{a}</td>{f"<td class=n>{b}</td>" if anni else ""}</tr>' for n, a, b in righe)
    return f"""<figure class="grafico">
  <h3>{_e(titolo)}</h3>
  {f'<p class="nota">{nota}</p>' if nota else ""}
  {legenda}
  <div class="barre">{"".join(corpo)}</div>
  <details class="dati"><summary>Dati in tabella</summary><table><thead><tr><th></th>{intest}</tr></thead><tbody>{tabella}</tbody></table></details>
</figure>"""


def grafico_giorni(s: dict) -> str:
    massimo = max(s["giorni"].values(), default=1)
    top = max(range(7), key=lambda g: s["giorni"].get(g, 0))
    colonne = "".join(
        f'<div class="g{" max" if g == top else ""}"><span class="q">{_perc(s["giorni"].get(g, 0), s["n"])}</span>'
        f'<span class="b" tabindex="0" style="height:{s["giorni"].get(g, 0) * 100 / massimo * .8:.2f}%" '
        f'data-s="{GIORNI[g].capitalize()}: {s["giorni"].get(g, 0)} richiami"></span></div>' for g in range(7))
    tabella = "".join(f'<tr><td>{GIORNI[g].capitalize()}</td><td class="n">{s["giorni"].get(g, 0)}</td></tr>' for g in range(7))
    return f"""<figure class="grafico">
  <h3>Giorno della settimana in cui escono i richiami, {s["anno"]}</h3>
  <div class="giorni">{colonne}</div>
  <div class="giorni-eti">{"".join(f"<span>{g[:3]}</span>" for g in GIORNI)}</div>
  <details class="dati"><summary>Dati in tabella</summary><table><tbody>{tabella}</tbody></table></details>
</figure>"""


def _riga_casi(lista: list[dict]) -> str:
    voci = []
    for c in lista[:4]:
        motivo = c["pericolo"] or NOMI_CATEGORIE.get(c["categoria"], "Altro").lower()
        if not c["pericolo"]:
            motivo = "rischio " + motivo if c["categoria"] not in ("fisico", "allergeni") else motivo
        quando = (f"il {_giorno_mese(c['dal'])}" if c["dal"] == c["al"]
                  else f"dal {_giorno_mese(c['dal'])} al {_giorno_mese(c['al'])}")
        elenco = "".join(f'<li><a href="../richiamo/{_e(i)}.html">{_e(nome)}</a> <span>{_giorno_mese(d)}</span></li>'
                         for i, nome, d in c["voci"])
        voci.append(f"""<details class="caso">
  <summary>
    <span class="n">{c["n"]} <small>richiami</small></span>
    <h3>{_e(_nome_marchio(c["marca"]))}</h3>
    <p>{_e(motivo[:1].upper() + motivo[1:])}, {quando}.</p>
    <span class="apri">Vedi i {c["n"]} richiami</span>
  </summary>
  <ul>{elenco}</ul>
</details>""")
    return f'<div class="casi">{"".join(voci)}</div>'


# ---------------------------------------------------------------------------
# Pagina
# ---------------------------------------------------------------------------

def _frase_variazione(ora: int, prima: int, anno_prima: int, stesso_periodo: bool) -> str:
    periodo = f"nello stesso periodo del {anno_prima}" if stesso_periodo else f"del {anno_prima}"
    if not prima:
        return ""
    if ora > prima:
        return f"in aumento del {round((ora - prima) * 100 / prima)}% rispetto ai {_num(prima)} {periodo}"
    if ora < prima:
        return f"in calo del {round((prima - ora) * 100 / prima)}% rispetto ai {_num(prima)} {periodo}"
    return f"tanti quanti {periodo}"


def pagina_anno(items: list[dict], anno: int, anni: list[int], oggi: str) -> tuple[str, str]:
    from .pagine import RIQUADRO_APP, SITO, pagina
    in_corso = anno == int(oggi[:4])
    ultimo = max((i["data_pubblicazione"][:10] for i in items
                  if (i.get("data_pubblicazione") or "")[:4] == str(anno)), default=f"{anno}-12-31")
    fino_al = ultimo[5:10] if in_corso else None
    ora = statistiche(items, anno, fino_al)
    prima = statistiche(items, anno - 1, fino_al)
    prima_intero = statistiche(items, anno - 1) if in_corso else prima
    ultimo_mese = int(ultimo[5:7]) if in_corso else 12
    confronto = prima["n"] > 0
    anni_graf = (anno - 1, anno) if confronto else None
    primo = min(i["data_pubblicazione"][:10] for i in ora["richiami"]) if ora["richiami"] else f"{anno}-01-01"
    inizio = f"{anno}-01-01" if confronto else primo

    # --- Apertura
    variaz = _frase_variazione(ora["n"], prima["n"], anno - 1, in_corso)
    if in_corso:
        periodo = (f"Dati parziali: dal 1° gennaio al {_data(ultimo)}, confrontati con lo stesso periodo del {anno - 1}. "
                   f"Il rapporto si aggiorna da solo a ogni nuovo richiamo e si chiude a fine anno.")
    elif confronto:
        periodo = f"Dal 1° gennaio al 31 dicembre {anno}, confrontato con il {anno - 1}."
    else:
        periodo = (f"Dal {_data(primo)}, il primo richiamo nell'archivio, al 31 dicembre {anno}. "
                   "È il primo anno dell'archivio: non c'è un anno prima con cui confrontarlo.")
    fine = ultimo if in_corso else f"{anno}-12-31"
    settimane = max(1, (date.fromisoformat(fine) - date.fromisoformat(inizio)).days + 1) / 7
    giorno_top = max(range(7), key=lambda g: ora["giorni"].get(g, 0))
    quota_top = ora["giorni"].get(giorno_top, 0) / ora["n"] if ora["n"] else 0
    cifre = f"""<div class="cifre">
  <div class="cifra forte"><span class="val">{_num(ora["n"])}</span><span class="eti">richiami nel {anno}{" (finora)" if in_corso else ""}</span><span class="delta">{f'{_variazione(ora["n"], prima["n"])} sul {anno - 1}{" (stesso periodo)" if in_corso else ""}' if confronto else "primo anno dell'archivio"}</span></div>
  <div class="cifra"><span class="val">{_dec(ora["n"] / settimane)}</span><span class="eti">a settimana, in media</span><span class="delta">{f'{_dec(prima["n"] / settimane)} nel {anno - 1}' if confronto else "&nbsp;"}</span></div>
  <div class="cifra"><span class="val">{ora["revoche"]}</span><span class="eti">revoche</span><span class="delta">richiami ritirati perché il problema è rientrato</span></div>
  <div class="cifra"><span class="val">{_perc(ora["giorni"].get(giorno_top, 0), ora["n"])}</span><span class="eti">esce di {GIORNI[giorno_top]}</span><span class="delta">il giorno con più richiami</span></div>
</div>"""

    # --- Avvisi delle catene, a parte
    blocco_catene = ""
    if ora["solo_catene"]:
        from .pagine import nome_prodotto
        voci = "".join(
            f'<li><a href="../richiamo/{_e(i["id"])}.html">{_e(nome_prodotto(i))}</a> '
            f'<span>{_e(", ".join(i.get("catene") or []))} · {_giorno_mese(i["data_pubblicazione"])}</span></li>'
            for i in ora["solo_catene"][:12])
        altri = len(ora["solo_catene"]) - 12
        n = len(ora["solo_catene"])
        blocco_catene = f"""<aside class="riquadro-catene">
  <h2>In più: {n} {"avviso" if n == 1 else "avvisi"} solo dai supermercati</h2>
  <p>{"Questo richiamo è stato pubblicato" if n == 1 else "Questi richiami sono stati pubblicati"} da una catena sul proprio sito ma non {"è uscito" if n == 1 else "sono usciti"} sul portale del Ministero della Salute. MangioAvvisato li segnala lo stesso; non sono contati nei numeri di questa pagina, per confrontare gli anni allo stesso modo.</p>
  <ul>{voci}</ul>{f'<p class="tenue">E altri {altri}.</p>' if altri > 0 else ""}
</aside>"""

    # --- Mese per mese
    mese_top = max(range(1, ultimo_mese + 1), key=lambda m: ora["mesi"].get(m, 0))
    picco_testo = ""
    for c in ora["casi"]:
        if int(c["dal"][5:7]) == mese_top and c["n"] * 3 >= ora["mesi"].get(mese_top, 0):
            picco_testo = (f"Il picco di {_mese(mese_top)}: {c['n']} richiami su {ora['mesi'][mese_top]} "
                           f"riguardano un solo marchio, {_e(_nome_marchio(c['marca']))}.")
            break
    mesi_sopra = sum(1 for m in range(1, ultimo_mese + 1) if ora["mesi"].get(m, 0) > prima["mesi"].get(m, 0))
    testo_mesi = (f"<p>Il mese con più richiami è stato <strong>{_mese(mese_top)}</strong>, con {ora['mesi'].get(mese_top, 0)}. "
                  + (f"In {mesi_sopra} mesi su {ultimo_mese} i richiami sono stati più numerosi che nel {anno - 1}." if confronto else "")
                  + "</p>"
                  "<p>Un numero alto in un mese non vuol dire per forza tanti problemi diversi: "
                  "spesso un solo controllo porta al richiamo di molti prodotti della stessa azienda in pochi giorni.</p>")

    # --- Perché
    cat = sorted(NOMI_CATEGORIE, key=lambda k: -ora["categorie"].get(k, 0))
    righe_cat = [(NOMI_CATEGORIE[k], ora["categorie"].get(k, 0), prima["categorie"].get(k, 0)) for k in cat]
    principale = cat[0]
    cresciute = sorted((k for k in NOMI_CATEGORIE if prima["categorie"].get(k, 0) >= 10),
                       key=lambda k: -(ora["categorie"].get(k, 0) / prima["categorie"][k]))
    testo_cat = (f"<p>Il motivo più frequente è {_strong_frase(principale)}: "
                 f"{ora['categorie'][principale]} richiami, {_il_perc(ora['categorie'][principale], ora['n'])} del totale.</p>")
    if cresciute:
        k = cresciute[0]
        a, b = ora["categorie"].get(k, 0), prima["categorie"][k]
        if a > b * 1.3:
            spiegazione = ""
            caso = next((c for c in ora["casi"] if c["categoria"] == k and c["n"] >= (a - b) / 3), None)
            if caso:
                spiegazione = (f" Una parte della crescita viene da un solo caso: {caso['n']} richiami di "
                               f"{_e(_nome_marchio(caso['marca']))}.")
            testo_cat += (f"<p>La crescita più forte è per {_strong_frase(k)}: da {b} a {a} richiami."
                          f"{spiegazione}</p>")

    # --- Pericoli
    righe_per = [(n, v, prima["pericoli"].get(n, 0)) for n, v in ora["pericoli"].most_common(10)]
    nota_per = (f"Solo dove l'avviso indica la causa precisa: {ora['con_motivo_preciso']} richiami su {ora['n']} "
                f"nel {anno}" + (f", {prima['con_motivo_preciso']} nel {anno - 1}." if confronto else "."))
    nuovi = [n for n, v, b in righe_per if v >= 10 and v >= 2 * max(b, 1)] if confronto else []
    testo_per = ""
    if righe_per:
        testo_per = (f"<p>Tra i richiami con la causa scritta per esteso, la voce più frequente è "
                     f"«<strong>{_minuscolo(righe_per[0][0])}</strong>» "
                     f"({righe_per[0][1]}).")
        if nuovi:
            testo_per += f" Almeno raddoppiati rispetto al {anno - 1}: {_elenco(nuovi)}."
        testo_per += "</p>"
    allergeni = ora["allergeni"].most_common(8)
    blocco_allergeni = ""
    if allergeni:
        blocco_allergeni = f"""<figure class="grafico">
  <h3>Allergeni non dichiarati, {anno}</h3>
  <p class="nota">Allergene indicato nell'avviso, nei richiami per allergeni. Un richiamo può riguardarne più d'uno.</p>
  <ul class="gettoni">{"".join(f"<li>{_e(n)}<b>{v}</b></li>" for n, v in allergeni)}</ul>
</figure>"""

    # --- Cosa
    righe_prod = [(n, v, prima["prodotti"].get(n, 0)) for n, v in ora["prodotti"].most_common()]
    nota_prod = (f"Tipo di prodotto riconosciuto dal nome: {ora['con_prodotto']} richiami su {ora['n']}. "
                 "Gli altri hanno nomi troppo generici o commerciali per essere classificati.")
    testo_prod = ""
    if righe_prod:
        testo_prod = (f"<p>Il gruppo con più richiami è <strong>{righe_prod[0][0].lower()}</strong> ({righe_prod[0][1]}), "
                      f"seguito da {righe_prod[1][0].lower()} ({righe_prod[1][1]}).</p>" if len(righe_prod) > 1 else "")

    # --- Casi
    blocco_casi = ""
    if ora["casi"]:
        tot_casi = sum(c["n"] for c in ora["casi"])
        blocco_casi = f"""<section class="capitolo">
  <span class="num-cap">04</span>
  <h2>I casi che hanno pesato di più</h2>
  <div class="testo"><p>Quando un controllo trova un problema in uno stabilimento, il richiamo coinvolge spesso tutti i prodotti fatti lì. Nel {anno} {"c'è stato un caso" if len(ora["casi"]) == 1 else f'ci sono stati {len(ora["casi"])} casi'} di questo tipo, con almeno {EPISODIO_MIN} richiami{"" if len(ora["casi"]) == 1 else " ciascuno"}: {"vale da solo" if len(ora["casi"]) == 1 else "valgono da soli"} {tot_casi} richiami, {_il_perc(tot_casi, ora["n"])} del totale.{" Ecco i più grandi." if len(ora["casi"]) > 4 else ""}</p></div>
  {_riga_casi(ora["casi"])}
</section>"""

    # --- Quando e da dove
    testo_quando = (f"<p><strong>Un richiamo su {round(1 / quota_top) if quota_top else '–'} esce di {GIORNI[giorno_top]}</strong>. "
                    "Nel fine settimana se ne pubblicano pochissimi: chi controlla la dispensa il sabato trova già gli avvisi di tutta la settimana.</p>")
    if ora["con_sede"] >= 30:
        testo_quando += (f"<p>Quando l'avviso indica dove è stato fatto il prodotto ({ora['con_sede']} richiami), "
                         f"lo stabilimento è all'estero in {ora['esteri']} casi, {_il_perc(ora['esteri'], ora['con_sede'])}. "
                         "La gran parte dei prodotti richiamati è fatta in Italia.</p>")

    # --- Navigazione tra gli anni
    altri = "".join(f'<a href="{a}.html"{" aria-current=page" if a == anno else ""}>{a}{" (parziale)" if a == int(oggi[:4]) else ""}</a>' for a in sorted(anni, reverse=True))
    numero_cap = iter(["01", "02", "03", "04", "05", "06"])
    corpo = f"""<div class="rapporto">
<p class="briciole"><a href="../index.html">MangioAvvisato</a> › <a href="index.html">Rapporti annuali</a> › Rapporto {anno}{" (parziale)" if in_corso else ""}</p>
<nav class="altri-anni" aria-label="Altri anni">{altri}</nav>
<header class="apertura">
  <p class="occhiello">Rapporto {anno}{" · dati parziali" if in_corso else ""}</p>
  <h1>I richiami alimentari in Italia nel {anno}</h1>{f'<p class="parziale">Anno in corso: dati al {_data(ultimo)}</p>' if in_corso else ""}
  <p class="catenaccio">{_num(ora["n"])} richiami pubblicati{" finora" if in_corso else ""}{", " + variaz if variaz else ""}. Ecco cosa è stato richiamato, perché e quando.</p>
  <p class="periodo">{periodo}</p>
  <p class="scarica"><a href="{anno}.pdf" download>Scarica il rapporto in PDF</a></p>
</header>
{cifre}
{blocco_catene}

<section class="capitolo">
  <span class="num-cap">{next(numero_cap)}</span>
  <h2>Mese per mese</h2>
  <div class="testo">{testo_mesi}</div>
  {grafico_mesi(ora, prima, ultimo_mese, (mese_top, picco_testo))}
</section>

<section class="capitolo">
  <span class="num-cap">{next(numero_cap)}</span>
  <h2>Perché si richiama un alimento</h2>
  <div class="testo">{testo_cat}</div>
  {grafico_barre("Richiami per tipo di rischio", "Categoria indicata dal Ministero della Salute.", righe_cat, anni_graf)}
  {f'<div class="testo">{testo_per}</div>' if testo_per else ""}
  {grafico_barre("Le cause più frequenti", nota_per, righe_per, anni_graf) if righe_per else ""}
  {blocco_allergeni}
</section>

<section class="capitolo">
  <span class="num-cap">{next(numero_cap)}</span>
  <h2>Che cosa viene richiamato</h2>
  <div class="testo">{testo_prod}</div>
  {grafico_barre("Richiami per tipo di prodotto", nota_prod, righe_prod, anni_graf) if righe_prod else ""}
</section>

{blocco_casi.replace('<span class="num-cap">04</span>', f'<span class="num-cap">{next(numero_cap)}</span>')}

<section class="capitolo">
  <span class="num-cap">{next(numero_cap)}</span>
  <h2>Quando e da dove</h2>
  <div class="testo">{testo_quando}</div>
  {grafico_giorni(ora)}
</section>

{RIQUADRO_APP}

<section class="capitolo metodo">
  <h2>Come è fatto questo rapporto</h2>
  <p>I numeri vengono dall'archivio di MangioAvvisato e contano i richiami pubblicati sul portale del Ministero della Salute, così ogni anno si confronta con gli altri allo stesso modo. Gli avvisi che le catene di supermercati pubblicano sui propri siti sono controllati da settembre 2026: quelli usciti anche sul portale del Ministero sono contati una volta sola, quelli pubblicati solo dalle catene sono elencati a parte. Ogni richiamo è contato una volta, nel giorno in cui è stato pubblicato; un prodotto richiamato in più formati o lotti può avere più avvisi. Le revoche sono contate a parte.</p>
  <p>La categoria di rischio è quella indicata dal Ministero. La causa precisa e gli allergeni sono letti dal testo dell'avviso, quando c'è; il tipo di prodotto è riconosciuto dal nome, in modo approssimativo. {f"Per l'anno in corso il confronto è con lo stesso periodo dell'anno prima: nel {anno - 1} intero i richiami sono stati {_num(prima_intero['n'])}." if in_corso else ""}</p>
  <p>Se citi questo rapporto, indica «MangioAvvisato, rapporto {anno}» con un link a questa pagina.</p>
</section>
</div>
{SCRIPT}"""
    titolo = f"Rapporto {anno}{' (parziale)' if in_corso else ''} sui richiami alimentari in Italia | MangioAvvisato"
    descrizione = (f"{_num(ora['n'])} richiami alimentari nel {anno}"
                   f"{' (al ' + _data(ultimo) + ')' if in_corso else ''}: mese per mese, per rischio, per prodotto. "
                   f"Confronto con il {anno - 1}.")
    piede = (f"MangioAvvisato · Rapporto {anno}" + (f" · dati parziali al {_data(ultimo)}" if in_corso else "")
             + f" · {SITO.replace('https://', '')}rapporto/{anno}.html")
    html = pagina(titolo, descrizione, f"{SITO}rapporto/{anno}.html", corpo,
                  extra_head=('<link rel="stylesheet" href="../rapporto.css">\n'
                              f'<meta name="piede-pdf" content="{_e(piede)}">\n'))
    return html, ultimo


def _nome_marchio(m: str) -> str:
    """CASCINA BALCARINO -> Cascina Balcarino; i nomi già scritti in minuscolo restano."""
    if m != m.upper():
        return m
    return " ".join(p if "." in p or (len(p) <= 3 and p.isalpha() and p not in ("DI", "DEL", "LA", "IL"))
                    else p.capitalize() for p in m.split()).replace(" Di ", " di ").replace(" Del ", " del ")


def _mese(m: int) -> str:
    from .pagine import MESI
    return MESI[m - 1]


def _categoria_frase(k: str) -> str:
    return {"microbiologico": "il rischio microbiologico", "chimico": "il rischio chimico",
            "fisico": "la presenza di corpi estranei", "allergeni": "la presenza di allergeni non dichiarati",
            "altro": "un altro motivo"}[k]


def _strong_frase(k: str) -> str:
    articolo, resto = _categoria_frase(k).split(" ", 1)
    return f"{articolo} <strong>{resto}</strong>"


def _minuscolo(voce: str) -> str:
    """Iniziale minuscola, tranne per i nomi propri dei microrganismi."""
    return voce if voce.split()[0] in ("Listeria", "Salmonella", "Escherichia", "Bacillus") else voce[:1].lower() + voce[1:]


def _elenco(voci: list[str]) -> str:
    voci = [_minuscolo(v) for v in voci]
    return voci[0] if len(voci) == 1 else ", ".join(voci[:-1]) + " e " + voci[-1]


def pagina_indice(items: list[dict], anni: list[int], oggi: str) -> str:
    from .pagine import SITO, pagina
    in_corso = int(oggi[:4])
    conta = {a: sum(1 for i in items if (i.get("data_pubblicazione") or "")[:4] == str(a) and i.get("tipo") != "revoca"
                    and del_ministero(i)) for a in anni}
    ultimo = max((i["data_pubblicazione"][:10] for i in items
                  if (i.get("data_pubblicazione") or "")[:4] == str(in_corso)), default=oggi)
    voci = []
    for a in sorted(anni, reverse=True):
        parziale = a == in_corso
        stato = f"Dati parziali al {_data(ultimo)}" if parziale else "Anno completo"
        voci.append(f'<a class="anno" href="{a}.html"><span class="tit">Rapporto {a}{" (parziale)" if parziale else ""}</span>'
                    f'<span class="val">{_num(conta[a])}</span><span class="eti">richiami</span>'
                    f'<span class="stato">{stato}</span></a>')
    # storia: un grafico a colonne, l'anno in corso tratteggiato
    tetto, tacche = _scala(max(conta.values(), default=1))
    colonne = "".join(
        f'<div class="g{" parz" if a == in_corso else ""}"><span class="q">{conta[a]}</span>'
        f'<span class="b" tabindex="0" style="height:{conta[a] * 100 / tetto * .82:.2f}%" '
        f'data-s="{a}: {conta[a]} richiami{" (parziale)" if a == in_corso else ""}"></span></div>' for a in anni)
    massimo = max(anni, key=lambda a: conta[a] if a != in_corso else -1)
    tabella = "".join(f'<tr><td>{a}{" (parziale)" if a == in_corso else ""}</td><td class="n">{conta[a]}</td></tr>' for a in anni)
    storia = f"""<figure class="grafico">
  <h3>Richiami pubblicati ogni anno, {anni[0]}–{anni[-1]}</h3>
  <p class="nota">Dal {_data(min(i["data_pubblicazione"] for i in items if i.get("data_pubblicazione")))}, il primo richiamo nell'archivio.{f" Il {in_corso} è parziale: dati al {_data(ultimo)}." if in_corso in anni else ""}</p>
  <div class="storia" style="grid-template-columns:repeat({len(anni)}, minmax(0, 1fr))">{colonne}</div>
  <div class="storia-eti" style="grid-template-columns:repeat({len(anni)}, minmax(0, 1fr))">{"".join(f"<span>{a}</span>" for a in anni)}</div>
  <details class="dati"><summary>Dati in tabella</summary><table><tbody>{tabella}</tbody></table></details>
</figure>"""
    testo = (f"<p>In {len(anni)} anni l'archivio conta {_num(sum(conta.values()))} richiami. L'anno completo con più richiami "
             f"è stato il <strong>{massimo}</strong>, con {_num(conta[massimo])}.</p>")
    corpo = f"""<div class="rapporto">
<p class="briciole"><a href="../index.html">MangioAvvisato</a> › Rapporti annuali</p>
<header class="apertura">
  <p class="occhiello">Rapporti annuali</p>
  <h1>I richiami alimentari in Italia, anno per anno</h1>
  <p class="catenaccio">Quanti sono, perché si richiama un alimento, che cosa viene richiamato e quando: i numeri dell'archivio di MangioAvvisato, con il confronto con l'anno prima.</p>
</header>
<div class="testo">{testo}</div>
{storia}
<div class="anni">{"".join(voci)}</div>
</div>
{SCRIPT}"""
    return pagina("Rapporti annuali sui richiami alimentari in Italia | MangioAvvisato",
                  f"I numeri dei richiami alimentari in Italia anno per anno dal {anni[0]}: per mese, rischio, prodotto.",
                  f"{SITO}rapporto/index.html", corpo, extra_head='<link rel="stylesheet" href="../rapporto.css">\n')


def genera(items: list[dict], out_dir: Path, oggi: str) -> list[tuple[str, str]]:
    """Scrive le pagine del rapporto; restituisce (indirizzo, data) per la sitemap."""
    from .pagine import SITO
    anni = [a for a in range(PRIMO_ANNO, int(oggi[:4]) + 1)
            if any((i.get("data_pubblicazione") or "")[:4] == str(a) for i in items)]
    if not anni:
        return []
    cartella = out_dir / "rapporto"
    cartella.mkdir(parents=True, exist_ok=True)
    (out_dir / "rapporto.css").write_text(STILE.strip() + "\n", encoding="utf-8")
    url = []
    for a in anni:
        html, ultimo = pagina_anno(items, a, anni, oggi)
        (cartella / f"{a}.html").write_text(html, encoding="utf-8")
        url.append((f"{SITO}rapporto/{a}.html", ultimo))
    (cartella / "index.html").write_text(pagina_indice(items, anni, oggi), encoding="utf-8")
    url.append((f"{SITO}rapporto/index.html", max(d for _, d in url)))
    return url
