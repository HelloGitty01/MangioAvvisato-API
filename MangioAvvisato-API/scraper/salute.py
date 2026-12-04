"""Controllo dei connettori fermi, con avviso tramite issue su GitHub.

Un connettore si rompe in silenzio quando una catena rifà il sito: l'elenco non si
legge più (errore, blocco) oppure si legge ma risulta vuoto. Dopo ogni esecuzione
il workflow lancia:

    python -m scraper.salute --issue

che apre una issue per ogni connettore fermo (GitHub manda un'email al proprietario
del repository) e la chiude da sola quando il connettore torna a funzionare. Una
issue per problema: nessuna email ripetuta a ogni esecuzione.

Regole (connettori attivi):
- nessuna lettura riuscita dell'elenco da più di ORE_SENZA_LETTURA ore;
- elenco letto ma senza avvisi da più di GIORNI_SENZA_AVVISI giorni, solo per le
  catene con un elenco storico (puo_essere_vuoto = False).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ORE_SENZA_LETTURA = 24
GIORNI_SENZA_AVVISI = 3
ETICHETTA = "connettore"


def _data(valore: str | None) -> datetime | None:
    try:
        d = datetime.fromisoformat(valore) if valore else None
    except ValueError:
        return None
    return d.replace(tzinfo=timezone.utc) if d and d.tzinfo is None else d


def problemi(stato: dict, connettori, adesso: datetime | None = None) -> list[dict]:
    adesso = adesso or datetime.now(timezone.utc)
    trovati = []
    for c in connettori:
        info = stato.get("connettori", {}).get(c.id, {})
        primo = _data(info.get("primo_controllo"))
        if primo is None:
            continue                                   # mai eseguito: niente da dire
        letto = _data(stato.get("fonti", {}).get(c.id))
        riferimento = letto or primo
        ore = (adesso - riferimento).total_seconds() / 3600
        if ore > ORE_SENZA_LETTURA:
            errore = info.get("ultimo_errore")
            trovati.append({
                "id": c.id, "nome": c.nome,
                "motivo": (f"l'elenco dei richiami non si legge da {int(ore)} ore"
                           + (f" (ultimo errore: {errore})" if errore else "")),
            })
            continue
        if not getattr(c, "puo_essere_vuoto", False):
            con_avvisi = _data(info.get("ultimo_con_avvisi")) or primo
            giorni = (adesso - con_avvisi).total_seconds() / 86400
            if giorni > GIORNI_SENZA_AVVISI and info.get("ultimo_numero") == 0:
                trovati.append({
                    "id": c.id, "nome": c.nome,
                    "motivo": f"l'elenco si legge ma risulta vuoto da {int(giorni)} giorni: probabilmente il sito è cambiato",
                })
    return trovati


def titolo(p: dict) -> str:
    return f"Connettore {p['nome']} fermo [{p['id']}]"


def corpo(p: dict) -> str:
    return (f"Il connettore **{p['nome']}** non funziona: {p['motivo']}.\n\n"
            "Cosa fare:\n"
            f"1. Actions → «Ricognizione catene» → Run workflow con catena `{p['id']}` e **Prova dei connettori** "
            "spuntata, per vedere cosa legge oggi.\n"
            f"2. Se il sito è cambiato, aggiornare `scraper/connettori/{p['id']}.py` con le pagine nuove "
            "(gruppo «connettori» nella ricognizione salva HTML e screenshot).\n"
            f"3. Se la catena non pubblica più i richiami, spegnere il connettore (`attivo = False`).\n\n"
            "Questa issue si chiude da sola quando il connettore torna a funzionare. "
            "I richiami del Ministero e delle altre catene continuano ad arrivare normalmente.\n\n"
            "@HelloGitty01")


def _gh(*argomenti: str) -> str:
    return subprocess.run(["gh", *argomenti], check=True, capture_output=True, text=True).stdout


def sincronizza_issue(trovati: list[dict], gh=_gh) -> list[str]:
    """Apre le issue per i problemi nuovi e chiude quelle dei connettori tornati a posto."""
    azioni = []
    aperte = json.loads(gh("issue", "list", "--label", ETICHETTA, "--state", "open", "--json", "number,title") or "[]")
    per_id = {}
    for i in aperte:
        if "[" in i["title"] and i["title"].endswith("]"):
            per_id[i["title"].rsplit("[", 1)[1][:-1]] = i["number"]
    attuali = {p["id"] for p in trovati}
    if any(p["id"] not in per_id for p in trovati):
        gh("label", "create", ETICHETTA, "--color", "D93F0B", "--description", "Connettore di una catena fermo", "--force")
    for p in trovati:
        if p["id"] not in per_id:
            gh("issue", "create", "--title", titolo(p), "--body", corpo(p), "--label", ETICHETTA)
            azioni.append(f"aperta: {titolo(p)}")
    for cid, numero in per_id.items():
        if cid not in attuali:
            gh("issue", "close", str(numero), "--comment", "Il connettore funziona di nuovo: chiusa automaticamente.")
            azioni.append(f"chiusa: #{numero} [{cid}]")
    return azioni


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument("--issue", action="store_true", help="apre e chiude le issue su GitHub (serve gh con GH_TOKEN)")
    args = ap.parse_args(argv)
    from .connettori import attivi
    try:
        stato = json.loads((args.data_dir / "stato.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stato = {}
    trovati = problemi(stato, attivi())
    for p in trovati:
        print(f"PROBLEMA {p['nome']}: {p['motivo']}")
    if not trovati:
        print("Connettori: tutti a posto.")
    if args.issue:
        for azione in sincronizza_issue(trovati):
            print(f"Issue {azione}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
