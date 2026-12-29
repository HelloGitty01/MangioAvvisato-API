"""Archivio persistente (data/richiami.json) e generazione dell'API statica (public/)."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from . import config, immagini
from .links import link_revocations

SUMMARY_FIELDS = (
    "id", "tipo", "data_pubblicazione", "marca", "denominazione",
    "motivo", "categoria_rischio", "lotti", "scadenza", "url", "pdf_url", "depubblicato",
    "revoca_di", "revocato_da", "revocato_il",
    "fonti", "catene", "punti_vendita",
    # id con cui il richiamo era comparso da una catena prima di essere unito (l'app li toglie dalla cache)
    "id_catene",
    # foto del prodotto in piccolo, per le righe degli elenchi (percorso dalla radice del sito)
    "miniatura",
)

# campi che un nuovo passaggio del Ministero non deve cancellare
CAMPI_FONTI = ("fonti", "fonti_dettaglio", "catene", "punti_vendita", "id_catene", "id_ministero")
# campi che si conservano se la nuova elaborazione non li ricalcola
# (le immagini restano se il PDF, questa volta, non si è potuto scaricare)
CAMPI_CONSERVATI = CAMPI_FONTI + ("immagini",)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def recall_id(url: str) -> str:
    """L'ultimo segmento dell'URL di dettaglio è stabile: 'pop-corn-0'."""
    return url.rstrip("/").rsplit("/", 1)[-1]


class Store:
    """Archivio dei richiami: un file JSON per mese di pubblicazione,
    data/richiami/AAAA-MM.json (più "senza-data.json" per i pochi senza data).

    Un file per mese tiene il repository leggero (ogni esecuzione modifica di
    solito solo il mese corrente) e facile da sfogliare (un centinaio di file).
    I formati precedenti (file unico data/richiami.json, oppure un file per
    richiamo) vengono letti e convertiti automaticamente al primo salvataggio.
    """

    def __init__(self, data_dir: Path):
        self.dir = data_dir / "richiami"
        self.legacy = data_dir / "richiami.json"
        self.items: dict[str, dict] = {}
        self._mese: dict[str, str] = {}          # id -> mese del file in cui si trova
        self._mesi_da_scrivere: set[str] = set()
        self._da_rimuovere: list[Path] = []
        if self.legacy.exists():
            self.items.update(json.loads(self.legacy.read_text(encoding="utf-8")) or {})
            self._da_rimuovere.append(self.legacy)
        if self.dir.exists():
            for f in sorted(self.dir.glob("*.json")):
                contenuto = json.loads(f.read_text(encoding="utf-8"))
                if isinstance(contenuto, dict) and "id" in contenuto:   # vecchio formato: un file per richiamo
                    self.items[contenuto["id"]] = contenuto
                    self._da_rimuovere.append(f)
                else:                                                   # formato attuale: un file per mese
                    for rid, item in contenuto.items():
                        self.items[rid] = item
                        self._mese[rid] = f.stem
        self._alias: dict[str, str] = {}
        for item in self.items.values():
            self._indicizza(item)
        # tutto ciò che arriva da un formato vecchio va riscritto nei file mensili
        for rid, item in self.items.items():
            if rid not in self._mese:
                self._mesi_da_scrivere.add(self.mese_di(item))

    @staticmethod
    def mese_di(item: dict) -> str:
        data = item.get("data_pubblicazione") or ""
        return data[:7] if len(data) >= 7 and data[4] == "-" else "senza-data"

    # --- stato dei controlli sul portale ---------------------------------------
    @property
    def _file_stato(self) -> Path:
        return self.dir.parent / "stato.json"

    def stato(self) -> dict:
        try:
            return json.loads(self._file_stato.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def segna_controllo_riuscito(self, quando: str | None = None, fonte: str = "ministero") -> None:
        """Registra l'ora dell'ultimo controllo andato a buon fine su una fonte."""
        stato = self.stato()
        quando = quando or now_iso()
        stato.setdefault("fonti", {})[fonte] = quando
        if fonte == "ministero":
            stato["ultimo_controllo_riuscito"] = quando
        self._file_stato.parent.mkdir(parents=True, exist_ok=True)
        self._file_stato.write_text(json.dumps(stato, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def scartato(self, fonte: str, rid: str) -> bool:
        return rid in self.stato().get("scartati", {}).get(fonte, {})

    def segna_scartato(self, fonte: str, rid: str, motivo: str) -> None:
        """Avviso di una catena da non importare: si ricorda, così non si riscarica."""
        stato = self.stato()
        stato.setdefault("scartati", {}).setdefault(fonte, {})[rid] = motivo
        self._file_stato.parent.mkdir(parents=True, exist_ok=True)
        self._file_stato.write_text(json.dumps(stato, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def segna_esito_connettore(self, fonte: str, avvisi: int | None = None, errore: str | None = None,
                               quando: str | None = None) -> None:
        """Esito della lettura dell'elenco di una catena, per accorgersi dei connettori fermi
        (sito cambiato, blocchi): numero di avvisi trovati oppure l'errore."""
        stato = self.stato()
        quando = quando or now_iso()
        info = stato.setdefault("connettori", {}).setdefault(fonte, {})
        info.setdefault("primo_controllo", quando)
        if errore is not None:
            info["ultimo_errore"] = errore[:300]
            info["ultimo_errore_il"] = quando
        else:
            info["ultimo_numero"] = avvisi
            if avvisi:
                info["ultimo_con_avvisi"] = quando
        self._file_stato.parent.mkdir(parents=True, exist_ok=True)
        self._file_stato.write_text(json.dumps(stato, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def avvisi_iniziali(self, fonte: str) -> set[str] | None:
        """Avvisi presenti sul sito quando il connettore è stato attivato (None = mai eseguito)."""
        iniziali = self.stato().get("avvisi_iniziali", {}).get(fonte)
        return None if iniziali is None else set(iniziali)

    def segna_avvisi_iniziali(self, fonte: str, ids: list[str]) -> None:
        stato = self.stato()
        stato.setdefault("avvisi_iniziali", {})[fonte] = sorted(ids)
        self._file_stato.parent.mkdir(parents=True, exist_ok=True)
        self._file_stato.write_text(json.dumps(stato, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def ore_dall_ultimo_controllo(self, adesso: datetime | None = None) -> float | None:
        valore = self.stato().get("ultimo_controllo_riuscito")
        if not valore:
            return None
        try:
            quando = datetime.fromisoformat(valore)
        except ValueError:
            return None
        adesso = adesso or datetime.now(timezone.utc)
        return (adesso - quando).total_seconds() / 3600

    def _indicizza(self, item: dict) -> None:
        for alias in [item.get("id_ministero"), *(item.get("id_catene") or [])]:
            if alias:
                self._alias[alias] = item["id"]

    def id_effettivo(self, rid: str) -> str | None:
        """Id del record che contiene questo richiamo (anche se arrivato da un'altra fonte)."""
        if rid in self.items:
            return rid
        return self._alias.get(rid)

    def has(self, rid: str) -> bool:
        return self.id_effettivo(rid) is not None

    def outdated(self, version: int) -> list[str]:
        """URL dei richiami elaborati con una versione dei parser precedente."""
        # Solo i richiami del Ministero: gli avvisi delle catene non si rielaborano
        # con il lettore delle pagine del Ministero.
        return [i["url"] for i in self.sorted_items()
                if i.get("versione_parser", 1) < version and config.DETAIL_PATH_MARKER in (i.get("url") or "")]

    def upsert(self, item: dict) -> None:
        old = self.items.get(item["id"], {})
        for campo in CAMPI_CONSERVATI:
            if campo in old and campo not in item:
                item[campo] = old[campo]
        item["prima_rilevazione"] = old.get("prima_rilevazione", now_iso())
        item["ultimo_aggiornamento"] = now_iso()
        self.items[item["id"]] = item
        self._indicizza(item)
        self._mesi_da_scrivere.add(self.mese_di(item))
        if item["id"] in self._mese:          # se la data è cambiata, va riscritto anche il mese vecchio
            self._mesi_da_scrivere.add(self._mese[item["id"]])

    def save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        if self._mesi_da_scrivere:
            per_mese: dict[str, dict] = {}
            for rid, item in self.items.items():
                per_mese.setdefault(self.mese_di(item), {})[rid] = item
            for mese in sorted(self._mesi_da_scrivere):
                f = self.dir / f"{mese}.json"
                voci = per_mese.get(mese)
                if not voci:
                    f.unlink(missing_ok=True)
                    continue
                tmp = self.dir / f"{mese}.json.tmp"
                tmp.write_text(json.dumps(dict(sorted(voci.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                tmp.replace(f)
                for rid in voci:
                    self._mese[rid] = mese
            self._mesi_da_scrivere.clear()
        for f in self._da_rimuovere:
            f.unlink(missing_ok=True)
        self._da_rimuovere.clear()

    def sorted_items(self) -> list[dict]:
        return sorted(
            self.items.values(),
            key=lambda i: (i.get("data_pubblicazione") or "", i.get("prima_rilevazione") or ""),
            reverse=True,
        )


def con_fonti(item: dict) -> dict:
    """I record del Ministero precedenti alle fonti multiple non hanno i campi delle fonti."""
    if item.get("fonti"):
        return item
    voce = {"id": "ministero", "nome": "Ministero della Salute", "tipo": "ministero",
            "url": item.get("url"), "data": item.get("data_pubblicazione")}
    return {**item, "fonti": ["ministero"], "fonti_dettaglio": [voce], "catene": item.get("catene") or []}


def summary(item: dict) -> dict:
    item = con_fonti(item)
    flat = {**item, **{k: v for k, v in (item.get("dettagli") or {}).items() if k in ("lotti", "scadenza")}}
    return {k: flat.get(k) for k in SUMMARY_FIELDS if flat.get(k) not in (None, []) or k in ("id", "tipo")}


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _load_content(path: Path, default):
    """Contenuti curati a mano (notizie, approfondimenti): un errore di
    sintassi nel file non deve bloccare la pubblicazione dei richiami."""
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        print(f"ATTENZIONE: {path.name} non è un JSON valido ({exc}): pubblico la versione vuota")
        return default


def con_foto_da_mostrare(items: list[dict]) -> list[dict]:
    """Nei dati per l'app solo le foto del prodotto: via i loghi ripetuti in
    molti richiami. Si aggiunge la miniatura per gli elenchi."""
    escluse = immagini.impronte_ripetute(items)
    risultato = []
    for i in items:
        if "immagini" in i:
            foto = immagini.da_mostrare(i, escluse)
            i = {**i, "immagini": foto}
            if foto:
                i["miniatura"] = foto[0].get("miniatura") or foto[0]["file"]
        risultato.append(i)
    return risultato


def build_public(store: Store, out_dir: Path, static_dir: Path | None = None, content_dir: Path | None = None) -> None:
    """Genera l'API statica. La cartella viene ricreata da zero a ogni esecuzione.

    I dati per l'app sono in v2: tutti i richiami, con le fonti, più fonti.json.
    (La v1, con i soli richiami del Ministero, serviva alle app fino alla 1.0.6
    ed è stata tolta.)
    """
    if out_dir.exists():
        shutil.rmtree(out_dir)
    # richiami e revoche inseriti a mano (contenuti/manuali) non ancora in archivio
    from .manuali import importa
    for rid in importa(store):
        print(f"Inserito a mano: {rid}")
    # collegamenti revoca <-> richiamo, ricalcolati a ogni pubblicazione
    links = link_revocations(list(store.items.values()))
    # revoche inserite a mano: il collegamento è quello indicato nel modulo
    for r in store.items.values():
        if r.get("tipo") == "revoca" and r.get("inserito_a_mano") and r.get("revoca_di") in store.items:
            links.setdefault(r["id"], {})["revoca_di"] = r["revoca_di"]
            links.setdefault(r["revoca_di"], {}).update({"revocato_da": r["id"], "revocato_il": r.get("data_pubblicazione")})
    from .manuali import applica_correzioni, carica_correzioni   # import qui: manuali importa store
    correzioni = carica_correzioni()
    items = [con_fonti(applica_correzioni({**i, **links.get(i["id"], {})}, correzioni)) for i in store.sorted_items()]
    items = con_foto_da_mostrare(items)
    from .moduli import con_copia
    items = [con_copia(i) for i in items]

    news = approfondimenti = None
    if content_dir is not None:
        news = _load_content(content_dir / "news.json", [])
        news = sorted(news, key=lambda n: n.get("data", ""), reverse=True) if isinstance(news, list) else []
        approfondimenti = _load_content(content_dir / "approfondimenti.json", {"voci": []})

    _scrivi_versione(out_dir / "v2", items, store, news, approfondimenti, fonti=elenco_fonti(store))

    (out_dir / ".nojekyll").touch()
    cartella_img = store.dir.parent / immagini.CARTELLA_PUBBLICA
    if cartella_img.exists():
        shutil.copytree(cartella_img, out_dir / immagini.CARTELLA_PUBBLICA)
    cartella_avvisi = store.dir.parent / "avvisi"   # copie appiattite dei moduli PDF (scraper/moduli.py)
    if cartella_avvisi.exists():
        shutil.copytree(cartella_avvisi, out_dir / "avvisi", dirs_exist_ok=True)
    if static_dir and static_dir.exists():
        for f in static_dir.iterdir():
            if f.is_file():
                shutil.copy(f, out_dir / f.name)
            elif f.is_dir():   # sottocartelle (es. strumenti/)
                shutil.copytree(f, out_dir / f.name, dirs_exist_ok=True)

    # Pagine HTML dei richiami per i motori di ricerca: un errore qui non
    # deve mai bloccare la pubblicazione dei dati per l'app.
    try:
        from . import pagine
        n = pagine.genera_sito(items, out_dir, now_iso()[:10], store.stato().get("ultimo_controllo_riuscito"))
        print(f"Pagine del sito: {n} richiami")
    except Exception as exc:  # noqa: BLE001
        print(f"ATTENZIONE: pagine del sito non generate ({exc})")


def _scrivi_versione(cartella: Path, items: list[dict], store: Store, news, approfondimenti, fonti: list[dict] | None = None) -> None:
    summaries = [summary(i) for i in items]
    _write(cartella / "richiami.json", summaries)
    _write(cartella / "ultimi.json", summaries[: config.LATEST_COUNT])
    _write(cartella / "revoche.json", [s for s in summaries if s["tipo"] == "revoca"])
    for item in items:
        _write(cartella / "richiami" / f"{item['id']}.json", item)
        # Un avviso di una catena unito a un richiamo del Ministero cambia id: chi lo aveva
        # già in memoria (app fino alla 1.0.17) chiede ancora il vecchio indirizzo.
        for alias in item.get("id_catene") or []:
            if alias != item["id"]:
                _write(cartella / "richiami" / f"{alias}.json", item)
    _write(
        cartella / "meta.json",
        {
            "schema_version": config.SCHEMA_VERSION if fonti is None else 2,
            # Ora dell'ultimo controllo riuscito sul portale (quella mostrata dall'app);
            # se non è nota, l'ora di generazione.
            "generato_il": store.stato().get("ultimo_controllo_riuscito") or now_iso(),
            "pubblicato_il": now_iso(),
            "totale": len(items),
            "fonte": "Ministero della Salute - Richiami di prodotti alimentari da parte degli operatori"
            if fonti is None else "Ministero della Salute e catene di supermercati (vedi fonti.json)",
            "avvertenza": "Dati non ufficiali: fare sempre riferimento alla pubblicazione sul portale del Ministero della Salute.",
        },
    )
    if fonti is not None:
        _write(cartella / "fonti.json", fonti)
        # Avvisi delle catene già noti (in archivio o scartati), per catena: li usa il
        # segnalibro della raccolta manuale per non rimandare PDF inutili (scraper/manuale.py).
        noti: dict[str, set] = {}
        for rid in list(store.items) + list(store._alias):
            catena = rid.split("-", 1)[0]
            if catena != rid:
                noti.setdefault(catena, set()).add(rid)
        for catena, scartati in (store.stato().get("scartati") or {}).items():
            noti.setdefault(catena, set()).update(scartati)
        (cartella / "noti").mkdir(exist_ok=True)
        for catena, ids in noti.items():
            if catena in {f["id"] for f in fonti if isinstance(f, dict) and "id" in f}:
                _write(cartella / "noti" / f"{catena}.json", sorted(ids))
    if news is not None:
        _write(cartella / "news.json", news)
        _write(cartella / "approfondimenti.json", approfondimenti)


def elenco_fonti(store: Store) -> list[dict]:
    """Le fonti delle segnalazioni, con l'ora dell'ultimo controllo riuscito.
    Le catene compaiono anche quando il connettore è ancora in preparazione
    (attivo=false), così l'app può indicarle come in arrivo."""
    from .connettori import TUTTI

    controlli = store.stato().get("fonti", {})
    if "ministero" not in controlli and store.stato().get("ultimo_controllo_riuscito"):
        controlli["ministero"] = store.stato()["ultimo_controllo_riuscito"]
    fonti = [{
        "id": "ministero", "nome": "Ministero della Salute", "tipo": "ministero",
        "sito": "https://www.salute.gov.it/new/it/avvisi/avvisi-e-richiami-di-prodotti-alimentari/",
        "attivo": True, "ultimo_controllo": controlli.get("ministero"),
    }]
    for c in TUTTI:
        fonti.append({**c.descrizione(), "ultimo_controllo": controlli.get(c.id)})
    return fonti
