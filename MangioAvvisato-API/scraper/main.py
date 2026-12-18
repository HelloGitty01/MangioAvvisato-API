"""MangioAvvisato - scraper dei richiami alimentari del Ministero della Salute.

Uso:
    python -m scraper.main                      # esecuzione normale
    python -m scraper.main --url URL_DETTAGLIO  # elabora un solo richiamo (per prove)
    python -m scraper.main --only-build         # rigenera public/ senza scaricare nulla
    python -m scraper.main --backfill --max-new 300  # recupera lo storico, a blocchi
"""

from __future__ import annotations

import argparse
from datetime import date
import logging
import sys
import time

import requests
from pathlib import Path

from . import config, connettori, fusione, immagini, moduli
from .discovery import discover, normalize_url
from .fetch import BlockedError, Fetcher
from .parse import extract_pdf_text, parse_detail, parse_pdf_text, parse_record
from .store import Store, build_public, recall_id
from .connettori import comuni
from .connettori.comuni import AvvisoScartato, troppo_vecchio

log = logging.getLogger("mangioavvisato")

ROOT = Path(__file__).resolve().parent.parent


# Il page-data.json indica i PDF con un percorso relativo al server interno del
# Ministero: l'indirizzo pubblico si ricava provando i prefissi possibili e si
# memorizza il primo che restituisce davvero un PDF.
PDF_PREFIXES = ["/new", ""]
_pdf_prefix: str | None = None


def download_pdf(fetcher: Fetcher, path: str) -> tuple[str, bytes]:
    global _pdf_prefix
    prefixes = [_pdf_prefix] if _pdf_prefix is not None else PDF_PREFIXES
    last_exc: Exception | None = None
    for prefix in prefixes:
        url = config.BASE_URL + prefix + path
        try:
            content = fetcher.get(url).content
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            continue
        if content.startswith(b"%PDF"):
            if _pdf_prefix is None:
                log.info("Indirizzo pubblico dei PDF: %s<percorso>", config.BASE_URL + prefix)
            _pdf_prefix = prefix
            return url, content
        last_exc = RuntimeError(f"{url} non è un PDF")
    raise last_exc or RuntimeError("PDF non disponibile")


def process(fetcher: Fetcher, url: str, record: dict | None = None, cartella_immagini: Path | None = None,
            precedente: dict | None = None) -> dict:
    """Elabora un richiamo: dai dati dell'elenco se disponibili (basta il PDF),
    altrimenti dalla pagina di dettaglio.

    "precedente" è il record già in archivio, se c'è. Se il PDF non si scarica:
    - accesso bloccato dalla protezione anti-bot: con un record in archivio si
      solleva l'errore, il record resta com'è e si riprova alla prossima esecuzione
      (tre blocchi di fila fermano l'esecuzione);
    - altri errori su un record in archivio: si tengono i dettagli che aveva;
    - richiamo nuovo: si salva senza dettagli (la notifica conta più dei lotti)
      con versione_parser 0, così alla prossima esecuzione si rielabora.
    """
    if record is not None:
        item = parse_record(record, url)
    else:
        item = parse_detail(fetcher.get(url).text, url)
        item["pdf_path"] = None
    item["id"] = recall_id(url)
    item["versione_parser"] = config.PARSER_VERSION
    item["fonte"] = "Ministero della Salute"
    item["dettagli"] = {}
    try:
        if item.get("pdf_path"):
            item["pdf_url"], pdf = download_pdf(fetcher, item["pdf_path"])
        elif item.get("pdf_url"):
            pdf = fetcher.get(item["pdf_url"]).content
        else:
            pdf = None
        if pdf:
            item["dettagli"] = parse_pdf_text(extract_pdf_text(pdf, config.PDF_TIMEOUT))
    except Exception as exc:  # noqa: BLE001 - il PDF è un di più, non deve bloccare
        pdf = None
        if precedente is not None:
            if isinstance(exc, BlockedError):
                raise
            log.warning("PDF non elaborato per %s: %s (tengo i dettagli già in archivio)", url, exc)
            item["dettagli"] = precedente.get("dettagli") or {}
        else:
            log.warning("PDF non elaborato per %s: %s (riprovo alla prossima esecuzione)", url, exc)
            item["versione_parser"] = 0
    if pdf and cartella_immagini is not None:
        aggiungi_immagini(item, pdf, cartella_immagini)
    item.pop("pdf_path", None)
    return item


def aggiungi_immagini(item: dict, pdf: bytes, cartella: Path) -> None:
    """Foto del prodotto dal PDF. Se l'estrazione fallisce il campo resta
    assente e il record conserva le immagini che aveva già."""
    try:
        item["immagini"] = immagini.salva(pdf, item["id"], cartella, config.PDF_TIMEOUT)
    except Exception as exc:  # noqa: BLE001 - le immagini sono un di più
        log.warning("Immagini non estratte per %s: %s", item["id"], exc)


def _da_rileggere(record: dict | None, fonte: str) -> bool:
    return bool(record) and record.get("fonti") == [fonte] and \
        record.get("versione_connettore", 0) < comuni.VERSIONE_CONNETTORI


def aggiungi_foto(fetcher: Fetcher, item: dict, url: str, cartella: Path) -> None:
    """Foto del prodotto pubblicata dalla catena come immagine nella pagina (non in un PDF)."""
    try:
        item["immagini"] = immagini.salva_foto(fetcher.get(url).content, item["id"], cartella)
    except Exception as exc:  # noqa: BLE001 - le immagini sono un di più
        log.warning("Foto non salvata per %s: %s", item["id"], exc)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "public")
    ap.add_argument("--static-dir", type=Path, default=ROOT / "static")
    ap.add_argument("--content-dir", type=Path, default=ROOT / "contenuti")
    ap.add_argument("--max-new", type=int, default=config.MAX_NEW_PER_RUN)
    ap.add_argument("--url", action="append", help="elabora solo questo URL di dettaglio (ripetibile)")
    ap.add_argument("--backfill", action="store_true", help="sfoglia tutte le pagine dell'elenco per recuperare lo storico")
    ap.add_argument("--no-browser", action="store_true", help="non usare Playwright per la verifica anti-bot")
    ap.add_argument("--only-build", action="store_true", help="rigenera solo public/ dai dati esistenti")
    ap.add_argument("--new-ids-file", type=Path, default=None, help="scrive qui gli id dei nuovi richiami")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    store = Store(args.data_dir)
    new_ids: list[str] = []
    exit_code = 0

    if not args.only_build:
        fetcher = Fetcher(use_browser_fallback=not args.no_browser)
        try:
            exit_code = run(fetcher, store, args, new_ids)
        finally:
            fetcher.close()
        store.save()

    build_public(store, args.out_dir, args.static_dir, args.content_dir)
    if args.new_ids_file:
        args.new_ids_file.write_text("\n".join(new_ids) + ("\n" if new_ids else ""), encoding="utf-8")
    log.info("Nuovi richiami: %d. Totale in archivio: %d", len(new_ids), len(store.items))
    return exit_code


def esito_senza_dati(store: Store, adesso=None) -> int:
    """Codice di uscita quando il portale non ha restituito l'elenco.

    Un blocco isolato della protezione anti-bot è normale: se l'ultimo controllo
    riuscito è recente, l'esecuzione termina con un avviso (nessuna email di errore).
    Diventa un errore solo se i dati non si aggiornano da più di BLOCK_TOLERANCE_HOURS
    ore, o se non c'è mai stato un controllo riuscito.
    """
    ore = store.ore_dall_ultimo_controllo(adesso)
    if ore is not None and ore < config.BLOCK_TOLERANCE_HOURS:
        log.warning(
            "Portale temporaneamente non raggiungibile (ultimo controllo riuscito %.1f ore fa): riproverò alla prossima esecuzione",
            ore,
        )
        return 0
    if ore is None:
        log.error("Nessun richiamo trovato e nessun controllo riuscito registrato: il sito potrebbe aver cambiato struttura o bloccato l'accesso")
    else:
        log.error("Nessun richiamo trovato da %.1f ore: il sito potrebbe aver cambiato struttura o bloccato l'accesso", ore)
    return 3


def run(fetcher: Fetcher, store: Store, args, new_ids: list[str]) -> int:
    exit_code = 0
    try:
        urls, records = ([normalize_url(u) for u in args.url], {}) if args.url else discover(fetcher, backfill=args.backfill)
    except (BlockedError, requests.RequestException) as exc:
        # anche un errore del server (HTTP 500, timeout) è un'indisponibilità temporanea
        log.warning("%s", exc)
        urls, records = [], {}
    if not urls and not args.url:
        # Spesso la verifica anti-bot si supera con una sessione nuova, dopo una breve attesa.
        log.info("Portale non raggiungibile: nuovo tentativo tra %d secondi con un browser nuovo", config.BLOCK_RETRY_WAIT)
        fetcher.reset_browser()
        time.sleep(config.BLOCK_RETRY_WAIT)
        try:
            urls, records = discover(fetcher, backfill=args.backfill)
        except (BlockedError, requests.RequestException) as exc:
            log.warning("%s", exc)
            urls, records = [], {}
    if urls and not args.url:
        store.segna_controllo_riuscito()

    todo = [u for u in urls if args.url or not store.has(recall_id(u))]
    outdated = [] if args.url else [u for u in store.outdated(config.PARSER_VERSION) if u not in todo]
    log.info(
        "Trovati %d richiami: %d nuovi, %d da rielaborare (parser aggiornato)",
        len(urls), len(todo), len(outdated),
    )
    todo += outdated
    if not urls:
        exit_code = esito_senza_dati(store)

    consecutive_failures = 0
    for n, url in enumerate(todo[: args.max_new], start=1):
        try:
            item = process(fetcher, url, records.get(url), cartella_immagini(args), precedente=store.items.get(store.id_effettivo(recall_id(url))))
            consecutive_failures = 0
        except BlockedError as exc:
            # Un richiamo irraggiungibile si salta; tre di fila indicano un blocco vero.
            consecutive_failures += 1
            if consecutive_failures >= 3:
                # L'elenco è stato letto: i richiami mancanti si elaborano alla prossima esecuzione.
                log.warning("%s", exc)
                log.warning("Tre richiami di fila non raggiungibili: interrompo, riprenderò alla prossima esecuzione")
                break
            log.warning("Salto %s: %s", url, exc)
            continue
        except Exception as exc:  # noqa: BLE001
            log.warning("Errore su %s: %s", url, exc)
            continue
        if not store.has(item["id"]):
            # Stesso richiamo già segnalato da una catena? Si aggancia a quel record:
            # stesso id (nessuna notifica doppia), dati ufficiali del Ministero.
            corrispondente = fusione.trova_corrispondente(item, store.items, solo_fonte="catena")
            if corrispondente is not None:
                log.info("%s coincide con %s, già segnalato da %s", item["id"], corrispondente["id"], ", ".join(corrispondente.get("catene") or []))
                item = fusione.integra_ministero(corrispondente, item)
            else:
                new_ids.append(item["id"])
        else:
            item["id"] = store.id_effettivo(item["id"])
        store.upsert(item)
        log.info("OK %s - %s (%s)", item["id"], item.get("denominazione"), item.get("tipo"))
        store.save()  # dopo ogni richiamo: un'interruzione non fa perdere il lavoro fatto
    remaining = max(0, len(todo) - args.max_new)
    if remaining:
        log.info("Restano %d richiami da elaborare nelle prossime esecuzioni", remaining)

    if not args.url:
        esegui_connettori(fetcher, store, new_ids, cartella_immagini(args))
    return exit_code


def cartella_immagini(args) -> Path | None:
    data_dir = getattr(args, "data_dir", None)
    return data_dir / immagini.CARTELLA_PUBBLICA if data_dir else None


def esegui_connettori(fetcher: Fetcher, store: Store, new_ids: list[str], cartella_img: Path | None = None) -> None:
    """Avvisi delle catene di supermercati. Ogni connettore è indipendente:
    un errore su una catena non ferma le altre né il Ministero."""
    for connettore in connettori.attivi():
        try:
            avvisi = connettore.scopri(fetcher)
        except Exception as exc:  # noqa: BLE001
            log.warning("Connettore %s: avvisi non disponibili (%s)", connettore.nome, exc)
            store.segna_esito_connettore(connettore.id, errore=str(exc).splitlines()[0] if str(exc) else type(exc).__name__)
            continue
        store.segna_controllo_riuscito(fonte=connettore.id)
        store.segna_esito_connettore(connettore.id, avvisi=len(avvisi))
        iniziali = store.avvisi_iniziali(connettore.id)
        if iniziali is None:   # prima esecuzione: si registra ciò che c'era già
            iniziali = {connettore.id_avviso(a) for a in avvisi}
            store.segna_avvisi_iniziali(connettore.id, sorted(iniziali))
        nuovi = [a for a in avvisi
                 if not store.has(connettore.id_avviso(a)) and not store.scartato(connettore.id, connettore.id_avviso(a))]
        # Avvisi già importati solo da questa catena, letti da una versione precedente del
        # connettore: si rileggono per completare i dati (stesso id: nessuna nuova notifica).
        da_rileggere = [a for a in avvisi if _da_rileggere(store.items.get(connettore.id_avviso(a)), connettore.id)]
        log.info("Connettore %s: %d avvisi, %d da elaborare, %d da rileggere",
                 connettore.nome, len(avvisi), len(nuovi), len(da_rileggere))
        lavoro = [(a, False) for a in nuovi[: connettore.max_per_esecuzione]] + [(a, True) for a in da_rileggere[:10]]
        for avviso, rilettura in lavoro:
            rid = connettore.id_avviso(avviso)
            try:
                if troppo_vecchio(avviso.data):
                    raise AvvisoScartato(f"pubblicato il {avviso.data}, già coperto dall'archivio del Ministero")
                comuni.PDF_SCARICATI.clear()
                record = connettore.elabora(fetcher, avviso)
                if troppo_vecchio(record.get("data_pubblicazione")):
                    raise AvvisoScartato(f"datato {record.get('data_pubblicazione')}, già coperto dall'archivio del Ministero")
                if not record.get("data_pubblicazione"):
                    # La catena non indica la data: un avviso comparso dopo l'attivazione
                    # è nuovo (data di oggi); uno già presente all'attivazione è vecchio.
                    if rid in iniziali:
                        raise AvvisoScartato("data non indicata, già presente all'attivazione del connettore")
                    record["data_pubblicazione"] = date.today().isoformat()
                    record["data_stimata"] = True
            except AvvisoScartato as exc:
                if rilettura:   # già in archivio: si lascia com'è
                    store.upsert({**store.items[rid], "versione_connettore": comuni.VERSIONE_CONNETTORI})
                    store.save()
                    continue
                log.info("Connettore %s: avviso %s scartato (%s)", connettore.nome, rid, exc)
                store.segna_scartato(connettore.id, rid, str(exc))
                continue
            except Exception as exc:  # noqa: BLE001
                if " 404 " in f" {exc} ":
                    store.segna_scartato(connettore.id, rid, "documento non più disponibile (404)")
                log.warning("Connettore %s: avviso %s non elaborato (%s)", connettore.nome, avviso.url, exc)
                continue
            da_verificare = record.pop("_da_verificare", None)
            foto_url = record.pop("_foto_url", None)
            esistente = fusione.trova_corrispondente(record, store.items)
            if rilettura:
                da_verificare = None
            if da_verificare and esistente is None:
                # non si sa se sia un alimento e il Ministero non lo ha pubblicato: non si importa
                log.info("Connettore %s: avviso %s da verificare (%s)", connettore.nome, rid, da_verificare)
                store.segna_scartato(connettore.id, rid, f"da verificare: {da_verificare}")
                continue
            pdf = comuni.PDF_SCARICATI.pop(avviso.url, None)
            comuni.PDF_SCARICATI.clear()
            if pdf and cartella_img is not None:
                aggiungi_immagini(record, pdf, cartella_img)
            if pdf and cartella_img is not None:
                copia = moduli.salva(pdf, record["id"], cartella_img.parent / moduli.CARTELLA_PUBBLICA)
                if copia:
                    record["pdf_copia"] = copia
            if foto_url and not record.get("immagini") and cartella_img is not None:
                aggiungi_foto(fetcher, record, foto_url, cartella_img)
            record["versione_connettore"] = comuni.VERSIONE_CONNETTORI
            if rilettura:
                precedente = store.items[rid]
                if esistente is not None:   # ora riconosciuto come richiamo del Ministero: si unisce
                    log.info("%s: riletto, aggiunto come fonte a %s", rid, esistente["id"])
                    store._mesi_da_scrivere.add(store.mese_di(precedente))
                    del store.items[rid]
                    store.upsert(fusione.integra_catena(esistente, record))
                else:
                    record["prima_rilevazione"] = precedente.get("prima_rilevazione", record.get("prima_rilevazione"))
                    if precedente.get("data_stimata"):
                        record["data_pubblicazione"] = precedente["data_pubblicazione"]
                        record["data_stimata"] = True
                    record["versione_parser"] = config.PARSER_VERSION
                    store.upsert(record)
                    log.info("Riletto %s - %s (%s)", rid, record.get("denominazione"), connettore.nome)
                store.save()
                continue
            if esistente is not None:
                log.info("%s: aggiunto come fonte a %s", record["id"], esistente["id"])
                store.upsert(fusione.integra_catena(esistente, record))
            else:
                record["versione_parser"] = config.PARSER_VERSION
                store.upsert(record)
                new_ids.append(record["id"])
                log.info("OK %s - %s (%s)", record["id"], record.get("denominazione") or record.get("titolo"), connettore.nome)
            store.save()


if __name__ == "__main__":
    sys.exit(main())
