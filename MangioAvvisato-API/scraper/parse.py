"""Estrazione dei dati dalla pagina di dettaglio e dal modello PDF del richiamo.

La pagina di dettaglio riporta campi con etichetta ("Marca:", "Denominazione:",
"Data pubblicazione:", "Motivo della segnalazione:") e un link al PDF del
"Modello di richiamo", che contiene lotti, scadenze, stabilimento e così via.
Il parsing si basa sulle etichette di testo, non sulla struttura HTML, così
resiste meglio ai cambi di grafica del portale.
"""

from __future__ import annotations

import io
import re
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

MESI = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6,
    "luglio": 7, "agosto": 8, "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12,
}

DETAIL_LABELS = {
    "data_pubblicazione": "Data pubblicazione",
    "marca": "Marca",
    "denominazione": "Denominazione",
    "motivo": "Motivo della segnalazione",
}


# Caratteri persi per strada: alcuni avvisi arrivano dal portale con "¿" (o
# con il carattere di sostituzione "\ufffd") al posto di trattini e lettere
# accentate. Si ricostruiscono i casi riconoscibili.
_BROKEN = "[\u00bf\ufffd]"
_ACCENTS = {"a": "à", "e": "è", "i": "ì", "o": "ò", "u": "ù", "A": "À", "E": "È", "I": "Ì", "O": "Ò", "U": "Ù"}


def clean_text(text: str | None) -> str | None:
    """Ripara i caratteri rovinati e normalizza gli spazi."""
    if text is None:
        return None
    t = text
    # " ¿ " tra due parole era un trattino: "Salsicciotta ¿ COD 5" -> "Salsicciotta – COD 5"
    t = re.sub(r"\s" + _BROKEN + r"\s", " – ", t)
    # vocale + "¿" a fine parola era una vocale accentata: "TIRAMISU¿" -> "TIRAMISÙ", "citta¿" -> "città"
    t = re.sub(r"([aeiouAEIOU])" + _BROKEN + r"(?=[^\wÀ-ÿ]|$)", lambda m: _ACCENTS[m.group(1)], t)
    # apostrofo tipografico perso tra due lettere: "dell¿olio" -> "dell'olio"
    t = re.sub(r"(?<=[A-Za-zÀ-ÿ])" + _BROKEN + r"(?=[A-Za-zÀ-ÿ])", "'", t)
    # qualunque altro residuo diventa uno spazio
    t = re.sub(_BROKEN, " ", t)
    return re.sub(r"[ \t]+", " ", t).strip()


def parse_italian_date(text: str | None) -> str | None:
    """'8 agosto 2026' o '08/08/2026' -> '2026-08-08'."""
    if not text:
        return None
    text = text.strip().lower()
    m = re.search(r"(\d{1,2})\s+([a-zà]+)\s+(\d{4})", text)
    if m and m.group(2) in MESI:
        return date(int(m.group(3)), MESI[m.group(2)], int(m.group(1))).isoformat()
    m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None
    return None


def classify_risk(motivo: str | None) -> str:
    t = (motivo or "").lower()
    if "allerg" in t:
        return "allergeni"
    if "microbiolog" in t:
        return "microbiologico"
    if "chimic" in t:
        return "chimico"
    if "fisic" in t:
        return "fisico"
    return "altro"


FILE_EXTENSIONS = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".odt", ".zip", ".jpg", ".jpeg", ".png", ".webp")
GENERIC_LABEL_RE = re.compile(r"^([A-ZÀ-Ýa-zà-ý][^:]{1,60}):\s*(.*)$")


def _generic_fields(lines: list[str]) -> dict[str, str]:
    """Tutte le coppie 'Etichetta: valore' presenti nella pagina."""
    fields: dict[str, str] = {}
    for i, line in enumerate(lines):
        m = GENERIC_LABEL_RE.match(line)
        if not m or "http" in m.group(1).lower():
            continue
        label, value = m.group(1).strip(), m.group(2).strip()
        if not value and i + 1 < len(lines) and not GENERIC_LABEL_RE.match(lines[i + 1]):
            value = lines[i + 1]
        if value and label not in fields:
            fields[clean_text(label)] = clean_text(value)
    return fields


def _attachments(main, url: str) -> list[dict]:
    """Tutti i documenti collegati alla pagina (PDF, immagini, ecc.)."""
    seen: set[str] = set()
    out = []
    for a in main.find_all("a", href=True):
        href = urljoin(url, a["href"])
        path = href.lower().split("?")[0]
        if path.endswith(FILE_EXTENSIONS) and href not in seen:
            seen.add(href)
            out.append({"titolo": a.get_text(" ", strip=True) or None, "url": href})
    for img in main.find_all("img", src=True):
        src = urljoin(url, img["src"])
        if "/files/" in src and src not in seen:
            seen.add(src)
            out.append({"titolo": img.get("alt") or None, "url": src, "immagine": True})
    return out


def parse_detail(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    main = soup.find("main") or soup.body or soup
    lines = [ln.strip() for ln in main.get_text("\n").splitlines() if ln.strip()]

    fields: dict[str, str | None] = {key: None for key in DETAIL_LABELS}
    for i, line in enumerate(lines):
        for key, label in DETAIL_LABELS.items():
            if fields[key] is None and line.lower().startswith(label.lower()):
                value = line[len(label):].lstrip(" :").strip()
                # L'etichetta e il valore possono stare su righe diverse.
                if not value and i + 1 < len(lines):
                    value = lines[i + 1]
                fields[key] = value or None

    fields = {k: clean_text(v) for k, v in fields.items()}
    h1 = main.find("h1")
    titolo = clean_text(h1.get_text(" ", strip=True)) if h1 else fields["denominazione"]

    allegati = _attachments(main, url)
    pdfs = [a for a in allegati if a["url"].lower().split("?")[0].endswith(".pdf")]
    modello = next((a for a in pdfs if "modello" in (a["titolo"] or "").lower()), None)
    pdf_url = (modello or (pdfs[0] if pdfs else {})).get("url")

    text_for_type = f"{titolo or ''} {fields['motivo'] or ''}".lower()
    return {
        "url": url,
        "titolo": titolo,
        "data_pubblicazione": parse_italian_date(fields["data_pubblicazione"]),
        "marca": fields["marca"],
        "denominazione": fields["denominazione"],
        "motivo": fields["motivo"],
        "categoria_rischio": classify_risk(fields["motivo"]),
        "tipo": "revoca" if "revoca" in text_for_type else "richiamo",
        "pdf_url": pdf_url,
        "allegati": allegati,
        "campi_pagina": _generic_fields(lines),
    }


def parse_record(node: dict, url: str) -> dict:
    """Richiamo costruito dai dati dell'elenco del portale (page-data.json),
    senza aprire la pagina di dettaglio. Il PDF si scarica a parte."""
    rel = node.get("relationships") or {}
    motivo = clean_text((rel.get("field_motivo_segnalazione") or {}).get("name"))
    titolo = clean_text(node.get("title"))
    files = rel.get("field_file_allegato") or []
    allegati = [{"titolo": f.get("filename"), "url": f.get("url")} for f in files if f.get("url")]
    text_for_type = f"{titolo or ''} {motivo or ''}".lower()
    return {
        "url": url,
        "titolo": titolo,
        "data_pubblicazione": parse_italian_date(node.get("dataPubblicazione") or node.get("field_data_pubblicazione")),
        "marca": clean_text(node.get("field_marca")),
        "denominazione": titolo,
        "motivo": motivo,
        "categoria_rischio": classify_risk(motivo),
        "tipo": "revoca" if "revoca" in text_for_type else "richiamo",
        # percorso relativo: l'indirizzo pubblico si ricava al momento del download
        "pdf_path": next((f.get("url") for f in files if (f.get("filemime") or "").endswith("pdf")), None),
        "pdf_url": None,
        "allegati": allegati,
        "campi_pagina": {},
        "depubblicato": bool(node.get("field_depubblicato")),
    }


# --- Modello PDF di richiamo ------------------------------------------------
# Le etichette seguono il "Modello standard per RICHIAMO-REVOCA" concordato tra
# Ministero e Regioni. I PDF compilati dagli operatori variano parecchio, quindi
# ogni campo ha più varianti e il testo grezzo viene comunque conservato.

PDF_FIELDS = {
    "denominazione_vendita": [r"denominazione di vendita"],
    "marchio": [r"marchio del prodotto"],
    "operatore": [r"nome o ragione sociale dell[' ’]?osa", r"nome o ragione sociale", r"ragione sociale"],
    "marchio_identificazione": [r"marchio di identificazione"],
    "produttore": [r"nome del produttore"],
    "sede_stabilimento": [r"sede dello stabilimento"],
    "lotti": [r"lott[oi] di produzione", r"numero di lotto", r"lott[oi]\b"],
    "scadenza": [r"data di scadenza", r"termine minimo di conservazione"],
    "peso_volume": [r"descrizione peso", r"peso\s*/\s*volume", r"unità di vendita"],
    "motivo_esteso": [r"motivo del richiamo"],
    "avvertenze": [r"avvertenze"],
}

# Etichette complete del "Modello standard per RICHIAMO" del Ministero. Le più
# lunghe vanno a capo nella loro cella e, estraendo il testo, le loro parole si
# mescolano al valore ("…il prodotto / è FERRI S.A.S. / commercializzato"):
# conoscendole per intero si riconoscono e si scartano ovunque compaiano.
FULL_LABELS = {
    "denominazione_vendita": "denominazione di vendita",
    "marchio": "marchio del prodotto",
    "operatore": "nome o ragione sociale dell'osa a nome del quale il prodotto è commercializzato",
    "marchio_identificazione": "marchio di identificazione dello stabilimento/del produttore",
    "produttore": "nome del produttore",
    "sede_stabilimento": "sede dello stabilimento",
    "lotti": "lotto di produzione",
    "scadenza": "data di scadenza o termine minimo di conservazione",
    "peso_volume": "descrizione peso/volume unità di vendita",
    "motivo_esteso": "motivo del richiamo",
    "avvertenze": "avvertenze",
}


def _norm(word: str) -> str:
    return word.lower().replace("’", "'").strip(":;,.()")


def _tokens(text: str) -> list[str]:
    return [t for t in (_norm(w) for w in re.split(r"[\s/]+", text)) if t]


_WORD_AT_START = re.compile(r"\s*/?\s*([^\s/]+)")


def _consume_label_words(text: str, remaining: list[str]) -> tuple[str, list[str]]:
    """Toglie dall'inizio del testo le parole che continuano l'etichetta."""
    remaining = list(remaining)
    while remaining:
        m = _WORD_AT_START.match(text)
        if not m or _norm(m.group(1)) != remaining[0]:
            break
        text = text[m.end():]
        remaining.pop(0)
    return text.strip().lstrip(":").strip(), remaining


def _match_label(line: str) -> tuple[str, str, list[str]] | None:
    """Se la riga inizia con un'etichetta nota restituisce il campo, il resto
    della riga e le parole dell'etichetta completa che devono ancora comparire."""
    low = line.lower().replace("’", "'")
    for key, patterns in PDF_FIELDS.items():
        for pattern in patterns:
            m = re.match(r"\s*(?:\d+[.)]\s*)?" + pattern, low)
            if not m:
                continue
            matched = _tokens(re.sub(r"^\s*\d+[.)]\s*", "", low[: m.end()]))
            full = _tokens(FULL_LABELS[key])
            start = next(
                (i for i in range(len(full)) if full[i : i + len(matched)] == matched),
                0,
            )
            remaining = full[start + len(matched):]
            rest, remaining = _consume_label_words(line[m.end():], remaining)
            return key, rest, remaining
    return None


# Nei moduli impaginati a tabella il valore di una riga corta finisce a volte
# appena sopra la sua etichetta: "...prodotto è commercializzato: / 0909262 /
# Lotto di produzione: / Marchio di identificazione...". Lo si sposta solo se
# è certo: un'unica riga arrivata dopo che l'etichetta precedente (andata a
# capo) era finita, un'etichetta senza valore subito seguita da un'altra, e un
# valore della forma giusta (un codice, una data, un peso). Altrimenti resta
# dov'è: meglio un campo vuoto che un lotto sbagliato.
_FORMA_SOPRA = {
    "lotti": lambda v: (re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9./-]*(?: [A-Za-z0-9./-]+)?", v) and re.search(r"\d", v)
                        and len(v) <= 25),
    "scadenza": lambda v: re.fullmatch(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}", v),
    "peso_volume": lambda v: re.search(r"\d+(?:[.,]\d+)?\s*(?:kg|g|gr|grammi|ml|cl|l|lt|litri)\b", v, re.I),
}


def _valore_sopra_etichetta(result: dict, campo: str, precedente: str | None, righe: list[str]) -> None:
    forma = _FORMA_SOPRA.get(campo)
    if result.get(campo) or not forma or not precedente or len(righe) != 1:
        return
    valore = righe[0]
    if forma(valore) and result.get(precedente) and result[precedente][-1] == valore and len(result[precedente]) > 1:
        result[precedente].pop()
        result[campo] = [valore]


# Pezzi dell'etichetta lunga dell'operatore rimasti nel valore perché scritti
# in modo diverso o letti male dall'OCR ("deII'OSA", "dell'05A", "del operatore").
_FRAMMENTI_OSA = re.compile(
    r"(?:\bnome o ragione sociale\b|\bde\s?[lI1H]{1,2}\s*['‘’`]?\s*[iI]?\s*['‘’`]?\s*[O0][S5][A4]\b|"
    r"\bdel operatore che commercializza o distribuisce il prodotto\b|\ba\s?nome\s?del\s?quale\b|\bdel quale\b|"
    r"\bil\s?prodotto\s?[eè]\b|\bcommercializzato\b|^\s*con cui\b)",
    re.I,
)


def _pulisci_operatore(valore: str) -> str:
    """Toglie dal nome dell'operatore i pezzi dell'etichetta; vuoto se non resta un nome."""
    if not _FRAMMENTI_OSA.search(valore):
        return valore
    pulito = clean_text(_FRAMMENTI_OSA.sub(" ", valore)).strip(" :;-_")
    return pulito if len(re.findall(r"[A-Za-zÀ-ÿ]", pulito)) >= 3 else ""


# Segnaposto lasciati nei modelli compilabili dove andrebbero le foto
# ("Inserire immagine uno: Inserire immagine due:"): non sono dati.
_SEGNAPOSTO = re.compile(
    r"(?<![^\W\d_])[^\W\d_]?ns[eèé]r[iìí]re?\s+(?:qui\s+)?(?:l['’]\s*)?immagin[ei]\s*(?:uno|due|tre|quattro|[1-9])?\s*:?", re.I)


def parse_pdf_text(text: str) -> dict:
    """Estrae i campi del modello di richiamo dal testo del PDF, riga per riga.

    Il valore di un campo è il testo dopo l'etichetta più le righe seguenti,
    fino alla prossima etichetta riconosciuta; le parole dell'etichetta andate
    a capo vengono scartate.
    """
    text = _SEGNAPOSTO.sub(" ", text)
    result: dict[str, list[str]] = {}
    current: str | None = None
    remaining: list[str] = []
    dopo_etichetta: list[str] = []      # righe arrivate dopo la fine dell'etichetta a capo
    in_attesa: tuple[str, str | None, list[str]] | None = None
    fine_etichetta = False
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if not line:
            continue
        hit = _match_label(line)
        if in_attesa:
            if hit:     # l'etichetta rimasta senza valore è subito seguita da un'altra
                _valore_sopra_etichetta(result, *in_attesa)
            in_attesa = None
        if hit:
            precedente, righe_dopo = current, dopo_etichetta
            current, rest, remaining = hit
            dopo_etichetta = []
            if current in result:  # campo già visto: si ignorano i duplicati
                current = None
                continue
            result[current] = [rest] if rest else []
            if not rest:
                in_attesa = (current, precedente, righe_dopo)
        elif current:
            prima = len(remaining)
            line, remaining = _consume_label_words(line, remaining)
            if line:
                result[current].append(line)
                if fine_etichetta:
                    dopo_etichetta.append(line)
            # riga fatta solo della coda dell'etichetta, che così finisce
            fine_etichetta = not line and prima and not remaining
            if fine_etichetta:
                dopo_etichetta = []
            continue
        fine_etichetta = False
    if in_attesa:
        _valore_sopra_etichetta(result, *in_attesa)

    out: dict[str, object] = {}
    for key, chunks in result.items():
        value = clean_text(" ".join(chunks)).strip(" :;-")
        if key == "operatore":
            value = _pulisci_operatore(value)
        if value:
            out[key] = value
    _lotti_da_elenco(out, text)
    if "lotti" in out and isinstance(out["lotti"], str):
        out["lotti"] = split_lots(str(out["lotti"]))

    # Ogni altra riga 'Etichetta: valore' non riconosciuta finisce in campi_extra.
    extra: dict[str, str] = {}
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        m = GENERIC_LABEL_RE.match(line)
        if m and not _match_label(line) and m.group(2).strip():
            extra.setdefault(clean_text(m.group(1)), clean_text(m.group(2)))
    # riga che è l'inizio di un campo già letto (es. avvertenze "Informazioni per il consumatore: ...")
    valori = [str(v) for v in out.values()]
    extra = {k: v for k, v in extra.items() if not any(x.startswith(f"{k}: {v}") for x in valori)}
    if extra:
        out["campi_extra"] = extra
    out["testo"] = text.strip()
    return out


# "Lotto di produzione: cfr elenco sotto riportato" e più in basso
# "Lotto 346 scadenza 20/12/2026", una riga per lotto.
_RIMANDO = re.compile(r"\b(?:cfr|vedi|vd|v\.)\b|elenco|sotto\s*riportat|di\s+seguito|allegat", re.I)
_RIGA_LOTTO = re.compile(
    r"^lott[oi]\s*(?:n\.?|nr\.?|di produzione)?\s*:?\s*(?P<lotto>[\w./-]+)"
    r"(?:\s*[-–,]?\s*(?:scadenza|scad\.?|tmc|da consumarsi[^\d]*|entro)\s*:?\s*(?P<data>\d{1,2}[./-]\d{1,2}[./-]\d{2,4}))?\s*$",
    re.I)


def _lotti_da_elenco(out: dict, text: str) -> None:
    rimanda_lotti = bool(_RIMANDO.search(str(out.get("lotti", ""))))
    rimanda_scad = bool(_RIMANDO.search(str(out.get("scadenza", ""))))
    if not (rimanda_lotti or rimanda_scad):
        return
    righe = [_RIGA_LOTTO.match(re.sub(r"\s+", " ", r).strip()) for r in text.splitlines()]
    righe = [m for m in righe if m]
    if not righe:
        return
    if rimanda_lotti:
        out["lotti"] = [m["lotto"] for m in righe]
    date_ = [m["data"] for m in righe if m["data"]]
    if rimanda_scad:
        if date_:
            out["scadenza"] = ", ".join(dict.fromkeys(date_))
        else:
            out.pop("scadenza", None)


def split_lots(text: str) -> list[str]:
    parts = re.split(r"\s*(?:[,;]|\be\b|\n)\s*", text)
    return [p.strip() for p in parts if p.strip()]


def extract_pdf_text(pdf_bytes: bytes, timeout: int = 60) -> str:
    """Testo del PDF, estratto in un processo separato con un tempo massimo."""
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "scraper.pdftext"],
        input=pdf_bytes,
        capture_output=True,
        timeout=timeout,
        check=True,
        cwd=str(__import__("pathlib").Path(__file__).resolve().parent.parent),
    )
    return result.stdout.decode("utf-8", errors="replace")
