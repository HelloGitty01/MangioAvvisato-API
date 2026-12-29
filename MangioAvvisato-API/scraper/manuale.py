"""Pagine delle catene raccolte a mano, quando il sito blocca il runner.

Alcuni siti (Esselunga da dicembre 2026) non rispondono ai server di GitHub ma
si aprono normalmente dal browser di casa. In quel caso si apre la pagina dei
richiami nel proprio browser e si clicca il segnalibro "MangioAvvisato:
raccogli" (pagina static/strumenti/esselunga.html): scarica un file
`<catena>-AAAA-MM-GG-HH-MM.json` con l'HTML della pagina e i PDF degli avvisi
non ancora in archivio. Il file si carica nella cartella manuale/ del
repository: il workflow parte da solo e il connettore, se il sito è ancora
bloccato, legge da lì.

Formato: {"catena", "creato" (ISO), "pagina", "html", "pdf": {url: base64}}.
I file più vecchi di GIORNI_VALIDITA non si usano e vengono cancellati.
"""

from __future__ import annotations

import base64
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger(__name__)

CARTELLA = Path(__file__).resolve().parent.parent / "manuale"
GIORNI_VALIDITA = 7


class Raccolta:
    def __init__(self, dati: dict, file: Path):
        self.file = file
        self.html: str = dati.get("html") or ""
        self.pagina: str = dati.get("pagina") or ""
        self.creato: str = dati.get("creato") or ""
        self.pdf: dict[str, bytes] = {}
        for url, b64 in (dati.get("pdf") or {}).items():
            try:
                self.pdf[url] = base64.b64decode(b64)
            except Exception:  # noqa: BLE001 - un PDF rovinato non invalida il resto
                log.warning("PDF non leggibile nella raccolta %s: %s", file.name, url)


def _creato(dati: dict) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(dati.get("creato", "")).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def piu_recente(catena: str, cartella: Path = CARTELLA, adesso: datetime | None = None) -> Raccolta | None:
    """Raccolta più recente e ancora valida per la catena; cancella quelle scadute."""
    adesso = adesso or datetime.now(timezone.utc)
    migliore: tuple[datetime, dict, Path] | None = None
    for f in sorted(cartella.glob(f"{catena}-*.json")) if cartella.exists() else []:
        try:
            dati = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("Raccolta manuale illeggibile: %s", f.name)
            continue
        creato = _creato(dati)
        if dati.get("catena") != catena or creato is None:
            continue
        if adesso - creato > timedelta(days=GIORNI_VALIDITA):
            log.info("Raccolta manuale scaduta, la cancello: %s", f.name)
            f.unlink(missing_ok=True)
            continue
        if migliore is None or creato > migliore[0]:
            migliore = (creato, dati, f)
    return Raccolta(migliore[1], migliore[2]) if migliore else None


class FetcherConRaccolta:
    """Serve i PDF della raccolta; il resto lo chiede al fetcher vero."""

    def __init__(self, fetcher, raccolta: Raccolta):
        self._fetcher = fetcher
        self._raccolta = raccolta

    def get(self, url: str, **kw):
        if url in self._raccolta.pdf:
            from .fetch import SimpleResponse
            return SimpleResponse(url, 200, {"content-type": "application/pdf"}, self._raccolta.pdf[url])
        return self._fetcher.get(url, **kw)

    def __getattr__(self, nome):
        return getattr(self._fetcher, nome)
