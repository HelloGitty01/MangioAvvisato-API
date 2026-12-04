"""Richiami inseriti a mano, correzioni e revoche, tramite i moduli delle issue di GitHub.

Moduli in .github/ISSUE_TEMPLATE/ (etichette "nuovo-richiamo", "correzione", "revoca");
il workflow «Richiami a mano» lancia, a ogni issue aperta o commento:

    python -m scraper.manuali --evento "$GITHUB_EVENT_PATH"

Agisce solo sulle issue e sui commenti del proprietario del repository.

- Nuovo richiamo: diventa un record con fonte "manuale" (e il nome di chi lo ha
  pubblicato, es. Lidl, come "catena"), scritto in contenuti/manuali/<id>.json; la
  pubblicazione successiva lo porta nell'archivio (importa). Il modulo non scrive
  mai in data/richiami, così non entra in conflitto con «Aggiorna richiami».
  Se nell'archivio c'è già un richiamo simile chiede conferma: commento «unisci»
  (diventa una fonte in più di quello esistente) o «diverso» (richiamo nuovo).
  Quando poi lo pubblica il Ministero, la fusione lo unisce come per le catene.
- Correzione: i campi indicati finiscono in contenuti/correzioni.json e vengono
  applicati a ogni pubblicazione, sopra i dati (lo scraper non li sovrascrive).
- Revoca: un record di tipo "revoca" collegato al richiamo.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

from . import fusione
from .links import norm
from .store import Store

CARTELLA_CONTENUTI = Path(__file__).resolve().parent.parent / "contenuti"
FILE_CORREZIONI = CARTELLA_CONTENUTI / "correzioni.json"
CARTELLA_MANUALI = CARTELLA_CONTENUTI / "manuali"   # un file per richiamo o revoca inseriti a mano
SITO = "https://mangioavvisato.it/"
FONTE = "manuale"

RISCHI = {"microbiologico": "microbiologico", "chimico": "chimico", "allergeni": "allergeni",
          "corpi estranei": "fisico", "fisico": "fisico", "altro": "altro"}

# etichette dei campi dei moduli -> chiave
CAMPI = {
    "prodotto": "prodotto", "marca": "marca", "lotti": "lotti", "scadenza": "scadenza",
    "data di pubblicazione": "data", "data": "data", "tipo di rischio": "rischio", "motivo": "motivo",
    "chi lo ha pubblicato": "pubblicato_da", "link all'avviso originale": "link", "link all’avviso originale": "link",
    "produttore": "produttore", "foto": "foto", "richiamo da correggere": "richiamo", "richiamo revocato": "richiamo",
    "link all'avviso di revoca": "link", "link all’avviso di revoca": "link", "note": "note",
}


# ---------------------------------------------------------------------------
# Lettura del modulo
# ---------------------------------------------------------------------------

def leggi_modulo(corpo: str) -> dict[str, str]:
    """Il testo di una issue creata da un modulo: "### Etichetta\\n\\nvalore" per campo."""
    campi: dict[str, str] = {}
    for blocco in re.split(r"^###\s+", corpo or "", flags=re.M)[1:]:
        etichetta, _, valore = blocco.partition("\n")
        etichetta = re.sub(r"\s*\*$", "", etichetta.strip()).lower()
        valore = valore.strip()
        chiave = CAMPI.get(etichetta)
        if chiave and valore and valore != "_No response_":
            campi[chiave] = valore
    return campi


def id_da_link(testo: str) -> str | None:
    """"https://mangioavvisato.it/richiamo/abc-123.html" (o il solo id) -> "abc-123"."""
    t = (testo or "").strip().split()[0] if (testo or "").strip() else ""
    t = t.split("?")[0].split("#")[0].rstrip("/")
    t = t.rsplit("/", 1)[-1]
    t = re.sub(r"\.(html|json)$", "", t)
    return t or None


def foto_nel_modulo(valore: str | None) -> str | None:
    if not valore:
        return None
    m = re.search(r"!\[[^\]]*\]\((https?://[^)\s]+)\)", valore) or re.search(r'<img[^>]+src="(https?://[^"]+)"', valore)
    return m.group(1) if m else None


def data_iso(valore: str | None, oggi: str) -> str:
    if valore:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", valore.strip())
        if m:
            return m.group(0)
        m = re.match(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", valore.strip())
        if m:
            return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return oggi


def slug(testo: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm(testo)).strip("-")[:60]


# ---------------------------------------------------------------------------
# Record
# ---------------------------------------------------------------------------

def record_nuovo(campi: dict, oggi: str) -> dict:
    prodotto = campi["prodotto"].strip()
    data = data_iso(campi.get("data"), oggi)
    chi = (campi.get("pubblicato_da") or "MangioAvvisato").strip()
    link = (campi.get("link") or "").strip() or None
    lotti = [l.strip(" ,;") for l in re.split(r"[\n,;]+", campi.get("lotti") or "") if l.strip(" ,;")]
    motivo = (campi.get("motivo") or "").strip() or None
    dettagli = {k: v for k, v in {
        "lotti": lotti or None, "scadenza": campi.get("scadenza"), "produttore": campi.get("produttore"),
        "motivo_esteso": motivo,
    }.items() if v}
    record = {
        "id": f"manuale-{slug(prodotto)}-{data}",
        "tipo": "richiamo",
        "url": link,
        "titolo": prodotto,
        "denominazione": prodotto,
        "marca": (campi.get("marca") or "").strip() or None,
        "motivo": motivo,
        "categoria_rischio": RISCHI.get((campi.get("rischio") or "").strip().lower(), "altro"),
        "data_pubblicazione": data,
        "fonte": chi,
        "fonti": [FONTE],
        "fonti_dettaglio": [{"id": FONTE, "nome": chi, "tipo": "catena", "url": link, "data": data}],
        "catene": [chi],
        "dettagli": dettagli,
        "inserito_a_mano": True,
    }
    return {k: v for k, v in record.items() if v not in (None, "", [], {})}


def record_revoca(originale: dict, campi: dict, oggi: str) -> dict:
    data = data_iso(campi.get("data"), oggi)
    link = (campi.get("link") or "").strip() or None
    return {
        "id": f"manuale-revoca-{originale['id']}"[:120],
        "tipo": "revoca",
        "url": link,
        "titolo": originale.get("titolo") or originale.get("denominazione"),
        "denominazione": originale.get("denominazione") or originale.get("titolo"),
        "marca": originale.get("marca"),
        "data_pubblicazione": data,
        "fonte": "MangioAvvisato",
        "fonti": [FONTE],
        "fonti_dettaglio": [{"id": FONTE, "nome": "MangioAvvisato", "tipo": "catena", "url": link, "data": data}],
        "catene": originale.get("catene") or ["MangioAvvisato"],
        "revoca_di": originale["id"],
        "dettagli": {k: v for k, v in {"note": campi.get("note")}.items() if v},
        "inserito_a_mano": True,
    }


# ---------------------------------------------------------------------------
# Correzioni (sovrapposte ai dati a ogni pubblicazione)
# ---------------------------------------------------------------------------

CAMPI_CORREGGIBILI = ("prodotto", "marca", "lotti", "scadenza", "motivo", "rischio", "produttore", "data")


def carica_correzioni(file: Path = FILE_CORREZIONI) -> dict:
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def correzione_da_modulo(campi: dict) -> dict:
    c = {}
    if campi.get("prodotto"):
        c["titolo"] = c["denominazione"] = campi["prodotto"].strip()
    if campi.get("marca"):
        c["marca"] = campi["marca"].strip()
    if campi.get("motivo"):
        c["motivo"] = campi["motivo"].strip()
    if campi.get("rischio") and campi["rischio"].strip().lower() in RISCHI:
        c["categoria_rischio"] = RISCHI[campi["rischio"].strip().lower()]
    if campi.get("data"):
        c["data_pubblicazione"] = data_iso(campi["data"], "")
    dettagli = {}
    if campi.get("lotti"):
        dettagli["lotti"] = [l.strip(" ,;") for l in re.split(r"[\n,;]+", campi["lotti"]) if l.strip(" ,;")]
    for k in ("scadenza", "produttore"):
        if campi.get(k):
            dettagli[k] = campi[k].strip()
    if campi.get("motivo"):
        dettagli["motivo_esteso"] = campi["motivo"].strip()
    if dettagli:
        c["dettagli"] = dettagli
    return c


ETICHETTE = {"titolo": "Prodotto", "marca": "Marca", "motivo": "Motivo", "categoria_rischio": "Tipo di rischio",
             "data_pubblicazione": "Data", "lotti": "Lotti", "scadenza": "Scadenza", "produttore": "Produttore"}


def _valore(v) -> str:
    if v in (None, "", []):
        return "—"
    return ", ".join(map(str, v)) if isinstance(v, list) else str(v)


def riepilogo(prima: dict, correzione: dict) -> list[str]:
    """Righe "Campo: vecchio → nuovo" per i campi che la correzione cambia."""
    righe = []
    if "denominazione" in correzione:
        # Il sito e l'app mostrano la denominazione (poi il titolo): confronto quella.
        mostrato = prima.get("denominazione") or prima.get("titolo")
        righe.append(f"- **{ETICHETTE['titolo']}**: {_valore(mostrato)} → {_valore(correzione['denominazione'])}")
    for k in ("marca", "categoria_rischio", "motivo", "data_pubblicazione"):
        if k in correzione:
            righe.append(f"- **{ETICHETTE[k]}**: {_valore(prima.get(k))} → {_valore(correzione[k])}")
    for k in ("lotti", "scadenza", "produttore"):
        if k in correzione.get("dettagli", {}):
            righe.append(f"- **{ETICHETTE[k]}**: {_valore((prima.get('dettagli') or {}).get(k))} → {_valore(correzione['dettagli'][k])}")
    return righe


def applica_correzioni(item: dict, correzioni: dict) -> dict:
    c = correzioni.get(item["id"])
    if not c:
        return item
    nuovo = {**item, **{k: v for k, v in c.items() if k != "dettagli" and not k.startswith("_")}}
    if c.get("dettagli"):
        nuovo["dettagli"] = {**(item.get("dettagli") or {}), **c["dettagli"]}
    nuovo["corretto_a_mano"] = True
    return nuovo


# ---------------------------------------------------------------------------
# Elaborazione delle issue
# ---------------------------------------------------------------------------

def _salva_correzioni(tutte: dict, file: Path) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(tutte, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _annulla(originale: dict | None, numero, file: Path, commenta) -> str:
    """Riporta il richiamo a com'era prima della correzione della issue indicata."""
    tutte = carica_correzioni(file)
    voce = tutte.get(originale["id"]) if originale else None
    if not voce or not any(x.get("issue") == numero for x in voce.get("_storico", [])):
        commenta("Non trovo questa correzione: forse è già stata annullata.")
        return "errore"
    if voce.get("_issue") != numero:
        commenta(f"Dopo questa è stata fatta un'altra correzione (#{voce.get('_issue')}): annulla prima quella.")
        return "errore"
    storico = [x for x in voce["_storico"] if x.get("issue") != numero]
    prima = next(x for x in voce["_storico"] if x.get("issue") == numero)["prima"]
    if prima:
        tutte[originale["id"]] = {**prima, "_storico": storico}
    else:
        del tutte[originale["id"]]
    _salva_correzioni(tutte, file)
    commenta(f"↩️ **Correzione annullata**: {SITO}richiamo/{originale['id']}.html torna com'era. "
             "Sarà online con la prossima pubblicazione.")
    return "annullato"


def _trova(store: Store, rid: str | None) -> dict | None:
    if not rid:
        return None
    effettivo = store.id_effettivo(rid)
    return store.items.get(effettivo)


def _scrivi(cartella: Path, record: dict) -> None:
    cartella.mkdir(parents=True, exist_ok=True)
    (cartella / f"{record['id']}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def importa(store: Store, cartella: Path = CARTELLA_MANUALI) -> list[str]:
    """Porta nell'archivio i richiami e le revoche inseriti a mano non ancora presenti.
    Un file con "unisci_a" aggiunge la segnalazione come fonte del richiamo indicato."""
    importati = []
    for f in sorted(cartella.glob("*.json")) if cartella.exists() else []:
        try:
            record = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        destinazione = record.pop("unisci_a", None)
        if destinazione:
            esistente = store.items.get(store.id_effettivo(destinazione))
            if esistente is not None and record["id"] not in (esistente.get("id_catene") or []):
                store.upsert(fusione.integra_catena(esistente, record))
                importati.append(record["id"])
        elif not store.has(record["id"]):
            store.upsert(record)
            importati.append(record["id"])
    if importati:
        store.save()
    return importati


def elabora(evento: dict, store: Store, cartella_immagini: Path | None, oggi: str,
            commenta, chiudi, scarica_foto=None, file_correzioni: Path = FILE_CORREZIONI,
            cartella_manuali: Path = CARTELLA_MANUALI) -> str:
    """Esegue l'azione chiesta dall'issue (o dal commento). Restituisce cosa è stato fatto:
    "pubblicato", "unito", "corretto", "revocato", "in attesa", "ignorato", "errore"."""
    issue = evento.get("issue") or {}
    proprietario = (evento.get("repository") or {}).get("owner", {}).get("login")
    commento = evento.get("comment")
    autore = (commento or issue).get("user", {}).get("login")
    etichette = {e["name"] for e in issue.get("labels", [])}
    chiusa_ma_annullabile = "correzione" in etichette and commento is not None
    if not proprietario or autore != proprietario or (issue.get("state") == "closed" and not chiusa_ma_annullabile):
        return "ignorato"
    campi = leggi_modulo(issue.get("body") or "")
    risposta = norm((commento or {}).get("body") or "").strip().split(" ")[0] if commento else ""

    if "nuovo-richiamo" in etichette:
        if not campi.get("prodotto"):
            commenta("Manca il nome del prodotto: modifica la issue e compila il campo «Prodotto».")
            return "errore"
        record = record_nuovo(campi, oggi)
        if store.has(record["id"]) or (cartella_manuali / f"{record['id']}.json").exists():
            commenta(f"Questo richiamo è già pubblicato: {SITO}richiamo/{store.id_effettivo(record['id'])}.html")
            chiudi()
            return "ignorato"
        simile = fusione.trova_corrispondente(record, store.items)
        if simile is not None and risposta not in ("unisci", "diverso"):
            if commento:
                return "ignorato"           # un commento qualsiasi: si aspetta la risposta
            fonti = ", ".join(d.get("nome", "") for d in simile.get("fonti_dettaglio", [])) or "Ministero della Salute"
            commenta(f"⚠️ **Possibile doppione**: nell'archivio c'è già «{simile.get('titolo')}»"
                     f"{' ' + simile['marca'] if simile.get('marca') else ''} del {simile.get('data_pubblicazione')} "
                     f"({fonti}): {SITO}richiamo/{simile['id']}.html\n\n"
                     "Rispondi `unisci` per aggiungerlo come fonte di quel richiamo, oppure `diverso` "
                     "per pubblicarlo come richiamo nuovo.")
            return "in attesa"
        foto = foto_nel_modulo(campi.get("foto"))
        if risposta == "unisci" and simile is not None:
            _scrivi(cartella_manuali, {**record, "unisci_a": simile["id"]})
            commenta(f"✅ **Unito** al richiamo esistente, come fonte in più: {SITO}richiamo/{simile['id']}.html\n\n"
                     "Sarà online con la prossima pubblicazione.")
            chiudi()
            return "unito"
        if foto and scarica_foto and cartella_immagini is not None:
            try:
                from . import immagini
                record["immagini"] = immagini.salva_foto(scarica_foto(foto), record["id"], cartella_immagini)
            except Exception as exc:  # noqa: BLE001 - la foto è un di più
                commenta(f"La foto non è stata salvata ({exc}); il richiamo è pubblicato senza.")
        record["prima_rilevazione"] = oggi
        _scrivi(cartella_manuali, record)
        commenta(f"✅ **Pubblicato**: {SITO}richiamo/{record['id']}.html\n\n"
                 "Sarà online sul sito e nell'app con la prossima pubblicazione, già avviata; "
                 "chi ha l'app riceverà la notifica se la data è degli ultimi 7 giorni.")
        chiudi()
        return "pubblicato"

    if "correzione" in etichette:
        rid = id_da_link(campi.get("richiamo", ""))
        originale = _trova(store, rid)
        if commento:
            if risposta != "annulla":
                return "ignorato"
            return _annulla(originale, issue.get("number"), file_correzioni, commenta)
        if originale is None:
            commenta(f"Non trovo il richiamo «{campi.get('richiamo')}». Incolla il link della sua pagina su mangioavvisato.it.")
            return "errore"
        c = correzione_da_modulo(campi)
        if not c:
            commenta("Nessun campo da correggere: compila almeno un campo oltre al link.")
            return "errore"
        tutte = carica_correzioni(file_correzioni)
        precedente = tutte.get(originale["id"], {})
        prima = applica_correzioni(originale, tutte)          # come appare oggi, correzioni comprese
        senza_storico = {k: v for k, v in precedente.items() if k != "_storico"}
        nuova = {**senza_storico, **c, "dettagli": {**precedente.get("dettagli", {}), **c.get("dettagli", {})},
                 "_issue": issue.get("number"),
                 "_storico": precedente.get("_storico", []) + [{"issue": issue.get("number"), "prima": senza_storico or None}]}
        if not nuova["dettagli"]:
            del nuova["dettagli"]
        tutte[originale["id"]] = nuova
        _salva_correzioni(tutte, file_correzioni)
        commenta(f"✅ **Corretto**: {SITO}richiamo/{originale['id']}.html\n\n" + "\n".join(riepilogo(prima, c))
                 + "\n\nLa correzione resta valida anche se il richiamo viene riletto dalla fonte. "
                   "Per tornare indietro rispondi `annulla` in questa issue.")
        chiudi()
        return "corretto"

    if "revoca" in etichette:
        if commento:
            return "ignorato"
        rid = id_da_link(campi.get("richiamo", ""))
        originale = _trova(store, rid)
        if originale is None:
            commenta(f"Non trovo il richiamo «{campi.get('richiamo')}». Incolla il link della sua pagina su mangioavvisato.it.")
            return "errore"
        if originale.get("revocato_da"):
            commenta("Questo richiamo risulta già revocato.")
            chiudi()
            return "ignorato"
        revoca = record_revoca(originale, campi, oggi)
        revoca["prima_rilevazione"] = oggi
        _scrivi(cartella_manuali, revoca)
        commenta(f"✅ **Revoca registrata** per {SITO}richiamo/{originale['id']}.html\n\nSarà online con la prossima pubblicazione.")
        chiudi()
        return "revocato"
    return "ignorato"


# ---------------------------------------------------------------------------
# Esecuzione dal workflow
# ---------------------------------------------------------------------------

def _gh(*argomenti: str) -> str:
    return subprocess.run(["gh", *argomenti], check=True, capture_output=True, text=True).stdout


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--evento", type=Path, required=True, help="file JSON dell'evento (GITHUB_EVENT_PATH)")
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    args = ap.parse_args(argv)
    evento = json.loads(args.evento.read_text(encoding="utf-8"))
    numero = str((evento.get("issue") or {}).get("number", ""))
    store = Store(args.data_dir)

    def commenta(testo: str) -> None:
        _gh("issue", "comment", numero, "--body", testo)

    def chiudi() -> None:
        _gh("issue", "close", numero)

    def scarica_foto(url: str) -> bytes:
        import requests
        token = os.environ.get("GH_TOKEN")
        intestazioni = {"Authorization": f"Bearer {token}"} if token and "github" in url else {}
        r = requests.get(url, headers=intestazioni, timeout=30)
        r.raise_for_status()
        return r.content

    esito = elabora(evento, store, args.data_dir / "immagini", date.today().isoformat(), commenta, chiudi, scarica_foto)
    print(f"Esito: {esito}")
    # per il workflow: pubblicare solo se qualcosa è cambiato
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"esito={esito}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
