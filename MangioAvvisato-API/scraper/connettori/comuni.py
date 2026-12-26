"""Strumenti comuni ai connettori: lettura del modello di richiamo, filtri, date."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone

from .. import config
from ..parse import classify_risk, clean_text, extract_pdf_text, parse_italian_date, parse_pdf_text, split_lots


class AvvisoScartato(Exception):
    """L'avviso non va importato (non alimentare, illeggibile, troppo vecchio...).
    Viene ricordato, così alle esecuzioni successive non si riscarica."""


# Cosa entra in MangioAvvisato: quello che pubblicherebbe il Ministero della Salute,
# cioè alimenti, integratori e materiali a contatto con gli alimenti (borracce,
# contenitori, pentole...). Le catene pubblicano nella stessa pagina anche richiami
# che il Ministero non tratta (giocattoli, cosmetici, elettronica: Safety Gate).
#
# Regola, in ordine:
#  1. PDF con il modello di richiamo ministeriale: entra sempre (si usa solo per
#     alimenti e materiali a contatto), qualunque sia il prodotto.
#  2. Senza modello: scartato se il nome è di una categoria che il Ministero non
#     tratta (NON_ALIMENTARI); entra se contiene parole del mondo alimentare o dei
#     materiali a contatto (ALIMENTARI).
#  3. Né l'uno né l'altro: "da verificare". Entra solo se lo stesso richiamo è già
#     nell'archivio del Ministero (come fonte in più); altrimenti si registra tra
#     gli scartati con il motivo, visibile nel registro di ogni esecuzione.
NON_ALIMENTARI = re.compile(
    r"\b("
    # giocattoli e infanzia
    r"giocattol|gioc[oh]i?\b|peluche|pupazz|bambol|personagg|\btoys?\b|shaker maker|hello kitty|slime|"
    r"costruzioni|puzzle|seggiolin|passeggin|culla|box per bambini|ciuccio|succhiett|"
    # cosmetici e cura della persona
    r"cosmetic|crema solare|solare spf|shampoo|balsamo per capelli|bagnoschiuma|docciaschiuma|sapone|deodorant|"
    r"dentifric|profum|smalto|rossetto|mascara|tinta per capelli|salviett|assorbent|pannolin|"
    # casa, pulizia, fai da te
    r"detersiv|candeggin|ammorbident|insetticid|assorbiumidit|adesiv|sabbia|stendibianch|"
    r"trapano|avvitator|seghett|attrezz|utensile elettrico|"
    # elettronica ed elettrodomestici
    r"aspirapolver|caricabatteri|power ?bank|lampad|elettrodomestic|frullator|bollitor|ferro da stiro|"
    r"friggitric|forno a microonde|microonde|tostapane|robot da cucina|impastatric|sbattitor|bilancia|"
    r"stufa|termoventilator|ventilator|condizionator|"
    r"asciugacapell|piastra per capelli|cavo usb|alimentatore|smartphone|tablet|cuffie|rowenta|batteri[ae] al litio|"
    # abbigliamento e sport
    r"scarp[ae]|calzatur|sandal|ciabatt|abbigliament|giacc[ah]|giubbott|maglie?tt|pantalon|zaino|casco|"
    r"biciclett|monopattin"
    r")",
    re.I,
)

ALIMENTARI = re.compile(
    r"\b("
    # latte, formaggi, uova
    r"latt[ei]|formagg|mozzarell|ricott|stracchin|gorgonzol|grana|parmigian|pecorin|provolon|taleggi|scamorz|"
    r"robiol|burrat|yogurt|kefir|burro|panna|uov[ao]|brie\b|camembert|emmental|fontina|asiago|feta\b|caciott|montasio|"
    # carne, salumi, pesce
    r"carn[ei]|pollo|tacchin|suin|bovin|vitell|agnell|salam|prosciutt|pancett|guancial|salsicc|wurstel|"
    r"mortadell|speck|bresaol|coppa|zampon|cotechin|trippa|hamburger|burger|polpett|cotolett|"
    r"pesc[ei]|tonn[oi]|salmon|merluzz|nasell|baccal|acciug|alic[ei]|sardin|sgombr|vongol|cozz|ostric|"
    r"gamber|calamar|polp|seppi|surimi|"
    # frutta, verdura, legumi
    r"frutt[ao]|verdur|insalat|rucol|spinac|zucchin|pomodor|passata|carciof|funghi|patat|cipoll|aglio|"
    r"ceci|fagiol|lenticch|pisell|soia|tofu|mela|banan|fragol|mirtill|lampon|uva\b|uvetta|fichi|datter|"
    r"nocciol|mandorl|pistacch|noci\b|arachid|anacard|semi\b|semi di|"
    # cereali, pane, dolci
    r"pasta|spaghett|tortell|gnocch|riso|farin|pane\b|pan |biscott|cracker|grissin|fette biscottate|"
    r"tort[ae]|merend|croissant|cornett|muffin|panetton|pandoro|colomba|brioche|crostat|"
    r"cioccolat|cacao|caramell|gelat|ghiaccio|miele|marmellat|confettur|zucchero|dolc[ei]|"
    r"cereali|muesli|barrett|snack|patatin|popcorn|"
    # condimenti, piatti pronti, bevande
    r"sale\b|pepe\b|spezi|curcum|origano|basilic|olio|aceto|maionese|ketchup|senape|salsa|sugo|sughi|"
    r"pesto|ragù|condiment|brodo|zupp|minestr|vellutat|surgelat|piatt[oi] pront|tramezzin|panin|"
    r"piadin|pizz|focacc|hummus|noodles|sushi|"
    r"bevand|succo|succhi|acqua|bibit|birra|vino|liquor|caffè|caffe|\btè\b|tisan|infus|"
    # infanzia, integratori
    r"omogeneizz|latte in polvere|lattant|proseguimento|alimento|alimentar|integrator|protein|proteic|vitamin|"
    r"nidina|aptamil|mellin|humana|plasmon|nipiol|"
    # materiali a contatto con gli alimenti
    r"borracc|bottigli|contenitor|vaschett|pentol|padell|tegam|casseruol|mestol|utensil[ei] da cucina|"
    r"posat|bicchier|tazz|caraff|tagliere|pellicola|per alimenti|a contatto con|moka|teiera|biberon|"
    # indizi: denominazioni d'origine, biologico, gusto, peso in grammi
    r"(dop|igp|doc|docg|stg|bio|gusto|ice cream|\d+\s?(g|gr|kg))\b|biologic"
    r")",
    re.I,
)


# Versione dei connettori: quando cambia, gli avvisi importati solo da una catena
# vengono riletti una volta per completare i dati (vedi main.esegui_connettori).
VERSIONE_CONNETTORI = 6   # 6: note scritte sopra il PDF (FreeText, Esselunga), lotti "cfr elenco sotto"


class AvvisoDaVerificare(AvvisoScartato):
    """Non si sa se sia un alimento: non si importa da solo, si registra con il motivo."""


def esito_prodotto(*testi: str | None) -> str:
    """"non_alimentare", "alimentare" o "incerto", secondo i nomi del prodotto."""
    testo = " ".join(t for t in testi if t)
    if NON_ALIMENTARI.search(testo):
        return "non_alimentare"
    if ALIMENTARI.search(testo):
        return "alimentare"
    return "incerto"


def sembra_alimentare(*testi: str | None) -> bool:
    return esito_prodotto(*testi) != "non_alimentare"


def record_senza_modello(connettore, avviso, *testi: str | None, **campi) -> dict:
    """Record quando il PDF non è il modello ministeriale (immagine, comunicato libero,
    nessun PDF): si decide dai nomi del prodotto se è un alimento (regola sopra)."""
    esito = esito_prodotto(avviso.titolo, *testi)
    if esito == "non_alimentare":
        raise AvvisoScartato("prodotto non alimentare")
    record = connettore.record_base(avviso, **campi)
    if esito == "incerto":
        record["_da_verificare"] = "senza modello ministeriale e senza parole del mondo alimentare nel nome"
    return record


def e_modello_di_richiamo(testo: str) -> bool:
    """Il testo è il modello di richiamo dei prodotti alimentari (Ministero della Salute)?"""
    t = testo.lower()
    return "denominazione di vendita" in t and "lotto" in t and "motivo del richiamo" in t


def troppo_vecchio(data_iso: str | None, oggi: date | None = None) -> bool:
    if not data_iso:
        return False
    try:
        giorni = ((oggi or date.today()) - date.fromisoformat(data_iso[:10])).days
    except ValueError:
        return False
    return giorni > config.CATENE_ETA_MASSIMA_GIORNI


def data_da_timestamp_ms(testo: str) -> str | None:
    """Data da un numero di 13 cifre (millisecondi) come quelli nei nomi dei file."""
    m = re.search(r"(?<!\d)(1[6-9]\d{11})(?!\d)", testo)
    if not m:
        return None
    return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc).date().isoformat()


def leggi_modello(testo: str) -> dict:
    """Campi del modello di richiamo, più data e marchio del prodotto (stanno sulla stessa riga)."""
    campi = parse_pdf_text(testo)
    m_data = re.search(r"Data\s*:\s*\[?\s*(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})", testo)
    m_marchio = re.search(r"Marchio del prodotto\s*:[ \t]*([^\n]+)", testo)
    campi["data_modello"] = parse_italian_date(m_data.group(1)) if m_data else None
    marchio = clean_text(m_marchio.group(1)) if m_marchio else None
    # campo vuoto nel modulo: la riga dopo è l'etichetta del campo successivo, non la marca
    campi["marchio_prodotto"] = None if not marchio or ETICHETTA_MODULO.match(marchio) else marchio
    lotti: list[str] = []
    for lotto in [pulisci_valore(l) for l in campi.get("lotti") or []]:
        for parte in split_lots(lotto):
            # "K155 - K175 - K176": più lotti separati da trattini, se ogni pezzo sembra un codice
            pezzi = [x.strip() for x in re.split(r"\s+[-–]\s+|\s*;\s*", parte) if x.strip()]
            if len(pezzi) > 1 and all(len(x) >= 3 and re.search(r"\d", x) for x in pezzi):
                lotti += pezzi
            else:
                lotti.append(parte)
    campi["lotti"] = list(dict.fromkeys(l for l in completa_lotti(lotti) if l and not RIMANDO.search(l)))
    if campi.get("scadenza") and RIMANDO.search(campi["scadenza"]):
        campi["scadenza"] = None
    return campi


# Etichette dei campi del modulo ministeriale, che non sono mai un valore.
ETICHETTA_MODULO = re.compile(
    r"(denominazione di vendita|nome o ragione sociale|lotto di produzione|marchio di identificazione|"
    r"nome del produttore|sede dello stabilimento|data di scadenza|descrizione peso|motivo del richiamo|avvertenze)",
    re.I,
)


def completa_lotti(lotti: list[str]) -> list[str]:
    """"V262871-019", "-020", "-021" -> "V262871-019", "V262871-020", "V262871-021":
    i lotti abbreviati ripetono la parte iniziale del precedente."""
    completi: list[str] = []
    for lotto in lotti:
        if re.fullmatch(r"[-–/]\s*\w+", lotto) and completi and re.search(r"[-–/]\w+$", completi[-1]):
            base = re.sub(r"[-–/]\w+$", "", completi[-1])
            lotto = base + "-" + re.sub(r"^[-–/]\s*", "", lotto)
        completi.append(lotto)
    return completi


# "Vedi immagine 2", "vedi foto allegata": il dato non è nel testo, meglio lasciarlo vuoto.
RIMANDO = re.compile(r"^\s*(vedi|vd\.?|come da|cfr\.?)\b.*\b(immagin|foto|allegat|etichett)", re.I)


def pulisci_valore(valore: str | None) -> str:
    """Toglie parentesi quadre ("[PL2116]") e parole del modulo ("INTERESSATO") dai valori."""
    v = re.sub(r"^\s*interessat[oi]\b[:\s]*", "", valore or "", flags=re.I)
    v = re.sub(r"[\[\]]", " ", v)
    return " ".join(v.split())


# Parole che indicano il tipo di rischio nelle descrizioni libere delle catene.
_RISCHI = [
    ("allergeni", r"allerg|(glutine|latte|uov[ao]|arachid|frutta a guscio|nocciol|mandorl|soia|senape|sedano|sesamo|solfit|lupin|crostace|mollusc|pesce)"
                  r"[^.]{0,80}(non dichiarat|non indicat|non riportat|non presente in etichetta)|(non dichiarat|tracce di)[^.]{0,60}"
                  r"(glutine|latte|uov[ao]|arachid|frutta a guscio|nocciol|mandorl|soia|senape|sedano|sesamo|solfit|lupin|crostace|mollusc)|"
                  r"presenza di (glutine|lattosio|latte|uova|arachidi|soia|senape|sesamo|lupini|frutta a guscio)\b"),
    ("microbiologico", r"microbiolog|listeri|salmonell|escherichia|e\.? ?coli|stec\b|botulin|clostridi|muff[ae]|norovirus|epatite|"
                       r"bacillus|campylobacter|enterobatter|enterococc|coliform|stafilococc|staphylococc|carica batteric|lievit[io] oltre|"
                       r"anisakis|parassit"),
    ("chimico", r"chimic|ocratossin|aflatossin|micotossin|ossido di etilene|pesticid|fitofarmac|residu[io] di|metalli pesanti|piombo|"
                r"cadmio|mercurio|arsenico|istamina|diossin|idrocarburi|\bipa\b|acrilammide|alcaloidi|3-mcpd|glicidil|sostanz[ae] non consentit|"
                r"patulin|fumonisin|deossinivalenol|zearalenon|cereulide|migrazion|solfiti oltre|antimicrobic|farmac[io] veterinar|"
                r"clorpirifo|chlorpyrifo|ossido di etilene|etilene ossido|fitofarmac|antiparassitar|"
                r"residu[oi] di (?:pesticid|fitosanitar)"),
    ("fisico", r"fisic|corp[oi] estrane|framment|vetro|schegg|plastica|metallic|metallo|osso|ossa\b|pietr|sassolin"),
]


def classifica_rischio(*testi: str | None) -> str:
    """Tipo di rischio da un testo libero; per i testi con le parole del Ministero vale classify_risk."""
    testo = " ".join(t for t in testi if t)
    esplicito = classify_risk(testo)
    if esplicito != "altro":
        return esplicito
    basso = testo.lower()
    for categoria, regola in _RISCHI:
        if re.search(regola, basso):
            return categoria
    return "altro"


# PDF scaricati durante l'elaborazione di un avviso: il ciclo principale ne
# ricava le foto del prodotto senza scaricarli una seconda volta.
PDF_SCARICATI: dict[str, bytes] = {}


def scarica_testo_pdf(fetcher, url: str) -> str:
    """Testo del documento dell'avviso. Di solito è un PDF; alcune catene (Aldi) servono
    il comunicato in altri formati: una pagina HTML si legge come testo, il resto
    (immagini, PDF illeggibili) dà testo vuoto e l'avviso si valuta dal nome."""
    risposta = fetcher.get(url)
    contenuto = risposta.content or b""
    if not contenuto.lstrip()[:5].startswith(b"%PDF"):
        if b"<html" in contenuto[:2000].lower() or b"<!doctype html" in contenuto[:2000].lower():
            from bs4 import BeautifulSoup
            pagina = BeautifulSoup(contenuto, "html.parser")
            for x in pagina.find_all(["script", "style", "nav", "header", "footer"]):
                x.decompose()
            return " ".join(pagina.get_text(" ", strip=True).split())
        return ""
    PDF_SCARICATI[url] = contenuto
    try:
        return extract_pdf_text(contenuto, config.PDF_TIMEOUT) or ""
    except Exception:  # noqa: BLE001 - PDF malformato o lettura scaduta: si valuta dal nome
        return ""


def motivo_breve(motivo: str | None) -> str | None:
    if not motivo:
        return None
    breve = re.split(r"(?<=[.;])\s", motivo.strip(), maxsplit=1)[0]
    return breve if len(breve) <= 160 else breve[:157].rstrip() + "…"


def motivo_da_testo_libero(testo: str) -> str | None:
    """Motivo del richiamo in un comunicato scritto a parole ("... a causa della possibile presenza di ...")."""
    t = " ".join((testo or "").split())
    m = (re.search(r"motivo del richiamo\s*:?\s*(.{5,200}?)(?:\.\s|$)", t, re.I)
         or re.search(r"(?:a causa d\w*|per (?:la |una )?)\s*((?:possibile |potenziale |presunta )?presenza\b.{3,180}?)(?:\.\s|$)", t, re.I)
         or re.search(r"\b((?:possibile |potenziale )?presenza di .{3,160}?)(?:\.\s|$)", t, re.I))
    return m.group(1).strip(" ,;") if m else None


def record_da_modello(connettore, avviso, campi: dict, **altri) -> dict:
    """Record del richiamo a partire dal modello ministeriale letto nel PDF."""
    motivo = campi.get("motivo_esteso")
    dettagli = {k: v for k, v in campi.items() if k not in ("data_modello", "marchio_prodotto") and v}
    marca_alternativa = altri.pop("marca", None)
    motivo_alternativo = altri.pop("motivo", None)
    return connettore.record_base(
        avviso,
        denominazione=campi.get("denominazione_vendita") or avviso.titolo,
        marca=campi.get("marchio_prodotto") or campi.get("operatore") or marca_alternativa,
        motivo=motivo_breve(motivo) or motivo_alternativo,
        categoria_rischio=classifica_rischio(motivo, motivo_alternativo, avviso.titolo),
        pdf_url=avviso.url if avviso.url.lower().split("?")[0].endswith(".pdf") else None,
        data_pubblicazione=avviso.data or campi.get("data_modello"),
        dettagli=dettagli,
        **altri,
    )


# --- Elenchi senza classi stabili ----------------------------------------------------
# Quando un sito cambia grafica i nomi delle classi cambiano, ma restano i link alle
# schede e la data accanto: si riconosce un avviso da questo.

_MESI = {m: i for i, m in enumerate(
    ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"], start=1)}
_DATA = re.compile(
    r"\b(\d{1,2})\s*(?:[/.-]\s*(\d{1,2})\s*[/.-]|\s+([a-zà]{3,})\.?\s+)\s*(\d{4})\b", re.I)


def data_nel_testo(testo: str) -> tuple[str | None, str]:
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


def _titolo_link(link, resto: str) -> str:
    # un titolo dichiarato (h2/h3/h4 o classe con "title"/"titolo") vale più del testo intero
    el = link.find(["h2", "h3", "h4", "h5"]) or link.find(class_=re.compile("title|titolo", re.I))
    testo = el.get_text(" ", strip=True) if el else resto
    return " ".join(testo.split()).strip(" -–|·,")


def avvisi_da_link(soup, base: str, schema) -> list:
    """Avvisi da ogni link il cui indirizzo corrisponde a `schema` (regex) e che ha
    una data nel testo del link o del riquadro che contiene solo quel link."""
    from urllib.parse import urljoin

    from .base import Avviso
    avvisi: dict[str, Avviso] = {}
    for link in soup.find_all("a", href=True):
        url = urljoin(base, link["href"])
        if not schema.search(url.split("?")[0]) or url in avvisi:
            continue
        testo = " ".join(link.get_text(" ", strip=True).split())
        data, resto = data_nel_testo(testo)
        riquadro = link.parent
        # risale finché il riquadro contiene solo link a questo avviso (immagine, titolo, "Maggiori informazioni")
        while riquadro is not None and riquadro.parent is not None and len(
                {urljoin(base, a["href"]) for a in riquadro.parent.find_all("a", href=True)
                 if schema.search(urljoin(base, a["href"]).split("?")[0])}) == 1:
            riquadro = riquadro.parent
        titolo_el = None
        if riquadro is not None:
            titolo_el = riquadro.find(["h2", "h3", "h4", "h5"]) or riquadro.find(class_=re.compile("title|titolo", re.I))
            if data is None:
                testo_riquadro = " ".join(riquadro.get_text(" ", strip=True).split())
                if len(_DATA.findall(testo_riquadro)) == 1:
                    data, _ = data_nel_testo(testo_riquadro)
        titolo = " ".join((titolo_el.get_text(" ", strip=True) if titolo_el else resto).split()).strip(" -–|·,")
        if data and titolo and not re.fullmatch(r"(?i)maggiori informazioni|scopri di più|leggi( tutto)?", titolo):
            avvisi[url] = Avviso(url=url, titolo=titolo, data=data)
    return list(avvisi.values())
