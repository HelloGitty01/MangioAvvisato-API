import json
from pathlib import Path

from scraper import manuali
from scraper.store import Store, build_public

CORPO = """### Prodotto

Crema spalmabile alle nocciole 400 g

### Marca

Choco Nussa

### Chi lo ha pubblicato

Lidl

### Link all'avviso originale

https://www.lidl.it/richiamo-crema

### Data di pubblicazione

04/12/2026

### Tipo di rischio

Allergeni

### Motivo

Presenza di latte non dichiarato in etichetta

### Lotti

L2634A
L2635A

### Scadenza

03/2027

### Produttore

_No response_

### Foto

![crema](https://github.com/user-attachments/assets/abc)
"""


def evento(corpo=CORPO, etichetta="nuovo-richiamo", autore="HelloGitty01", commento=None):
    e = {"repository": {"owner": {"login": "HelloGitty01"}},
         "issue": {"number": 12, "state": "open", "body": corpo, "user": {"login": autore}, "labels": [{"name": etichetta}]}}
    if commento:
        e["comment"] = {"body": commento, "user": {"login": autore}}
    return e


def esegui(tmp_path, store, ev):
    commenti, chiuse = [], []
    esito = manuali.elabora(ev, store, tmp_path / "immagini", "2026-12-04", commenti.append, lambda: chiuse.append(1),
                            scarica_foto=None, file_correzioni=tmp_path / "correzioni.json",
                            cartella_manuali=tmp_path / "manuali")
    return esito, commenti, bool(chiuse)


def ministero(id_, titolo, marca, data, lotti=None):
    return {"id": id_, "tipo": "richiamo", "titolo": titolo, "denominazione": titolo, "marca": marca,
            "data_pubblicazione": data, "fonti": ["ministero"], "url": f"https://www.salute.gov.it/{id_}",
            "dettagli": {"lotti": lotti or []}}


def test_modulo_letto():
    campi = manuali.leggi_modulo(CORPO)
    assert campi["prodotto"] == "Crema spalmabile alle nocciole 400 g" and campi["pubblicato_da"] == "Lidl"
    assert "produttore" not in campi                              # "_No response_"
    assert manuali.foto_nel_modulo(campi["foto"]) == "https://github.com/user-attachments/assets/abc"
    assert manuali.id_da_link("https://mangioavvisato.it/richiami/abc-123.html") == "abc-123"


def test_nuovo_richiamo_e_importazione(tmp_path):
    store = Store(tmp_path / "data")
    esito, commenti, chiusa = esegui(tmp_path, store, evento())
    assert esito == "pubblicato" and chiusa and "Pubblicato" in commenti[0]
    rid = "manuale-crema-spalmabile-alle-nocciole-400-g-2026-12-04"
    record = json.loads((tmp_path / "manuali" / f"{rid}.json").read_text())
    assert record["catene"] == ["Lidl"] and record["fonti"] == ["manuale"] and record["categoria_rischio"] == "allergeni"
    assert record["dettagli"]["lotti"] == ["L2634A", "L2635A"] and record["data_pubblicazione"] == "2026-12-04"
    assert not store.has(rid)                                    # il modulo non tocca l'archivio
    assert manuali.importa(store, tmp_path / "manuali") == [rid] and store.has(rid)
    assert manuali.importa(store, tmp_path / "manuali") == []    # una volta sola
    # la stessa issue di nuovo: già pubblicato
    esito, commenti, _ = esegui(tmp_path, store, evento())
    assert esito == "ignorato" and "già pubblicato" in commenti[0]


def test_solo_il_proprietario(tmp_path):
    esito, commenti, _ = esegui(tmp_path, Store(tmp_path / "data"), evento(autore="qualcuno"))
    assert esito == "ignorato" and not commenti and not (tmp_path / "manuali").exists()


def test_doppione_unisci_o_diverso(tmp_path):
    store = Store(tmp_path / "data")
    store.upsert(ministero("crema-nocciole", "Crema spalmabile alle nocciole", "Choco Nussa", "2026-12-03", ["L2634A"]))
    esito, commenti, chiusa = esegui(tmp_path, store, evento())
    assert esito == "in attesa" and not chiusa and "Possibile doppione" in commenti[0]
    assert esegui(tmp_path, store, evento(commento="grazie"))[0] == "ignorato"
    esito, commenti, chiusa = esegui(tmp_path, store, evento(commento="Unisci"))
    assert esito == "unito" and chiusa
    manuali.importa(store, tmp_path / "manuali")
    unito = store.items["crema-nocciole"]
    assert unito["fonti"] == ["ministero", "manuale"] and "Lidl" in unito["catene"]
    # «diverso»: pubblicato come richiamo a sé
    store2 = Store(tmp_path / "data2")
    store2.upsert(ministero("crema-nocciole", "Crema spalmabile alle nocciole", "Choco Nussa", "2026-12-03", ["L2634A"]))
    assert esegui(tmp_path / "b", store2, evento(commento="diverso"))[0] == "pubblicato"


def test_correzione_e_revoca_alla_pubblicazione(tmp_path, monkeypatch):
    store = Store(tmp_path / "data")
    store.upsert(ministero("salame-x", "Salame X", "Rossi", "2026-11-20", ["L1"]))
    store.save()
    corr = """### Richiamo da correggere

https://mangioavvisato.it/richiami/salame-x.html

### Prodotto

_No response_

### Tipo di rischio

Microbiologico

### Lotti

L1
L2
"""
    esito, commenti, chiusa = esegui(tmp_path, store, evento(corr, "correzione"))
    assert esito == "corretto" and chiusa
    salvate = json.loads((tmp_path / "correzioni.json").read_text())
    assert salvate["salame-x"]["categoria_rischio"] == "microbiologico" and salvate["salame-x"]["dettagli"]["lotti"] == ["L1", "L2"]
    rev = """### Richiamo revocato

https://mangioavvisato.it/richiami/salame-x.html

### Link all'avviso di revoca

https://www.esempio.it/revoca
"""
    assert esegui(tmp_path, store, evento(rev, "revoca"))[0] == "revocato"
    # alla pubblicazione: revoca importata e collegata, correzione applicata
    monkeypatch.setattr(manuali, "CARTELLA_MANUALI", tmp_path / "manuali")
    monkeypatch.setattr(manuali, "FILE_CORREZIONI", tmp_path / "correzioni.json")
    monkeypatch.setattr(manuali.importa, "__defaults__", (tmp_path / "manuali",))
    monkeypatch.setattr(manuali.carica_correzioni, "__defaults__", (tmp_path / "correzioni.json",))
    build_public(store, tmp_path / "public")
    dettaglio = json.loads((tmp_path / "public" / "v2" / "richiami" / "salame-x.json").read_text())
    assert dettaglio["categoria_rischio"] == "microbiologico" and dettaglio["dettagli"]["lotti"] == ["L1", "L2"]
    assert dettaglio["revocato_da"] == "manuale-revoca-salame-x" and dettaglio["corretto_a_mano"]


def test_correzione_prima_dopo_e_annulla(tmp_path):
    store = Store(tmp_path / "data")
    store.upsert(ministero("salame-x", "Salame X", "Rossi", "2026-11-20", ["L1", "L2"]))
    modulo = lambda lotti: f"""### Richiamo da correggere

https://mangioavvisato.it/richiami/salame-x.html

### Lotti

{lotti}
"""  # noqa: E731
    ev1 = evento(modulo("L3"), "correzione")
    esito, commenti, _ = esegui(tmp_path, store, ev1)
    assert esito == "corretto" and "**Lotti**: L1, L2 → L3" in commenti[0] and "annulla" in commenti[0]
    ev2 = evento(modulo("L1\nL2\nL3"), "correzione"); ev2["issue"]["number"] = 13
    assert "**Lotti**: L3 → L1, L2, L3" in esegui(tmp_path, store, ev2)[1][0]   # "prima" comprende la correzione precedente
    # annullare la prima mentre ce n'è una dopo: no
    chiusa = evento(modulo("L3"), "correzione", commento="annulla"); chiusa["issue"]["state"] = "closed"
    esito, commenti, _ = esegui(tmp_path, store, chiusa)
    assert esito == "errore" and "#13" in commenti[0]
    # annullare la seconda, poi la prima: si torna ai dati originali
    a2 = evento(modulo("L1\nL2\nL3"), "correzione", commento="Annulla"); a2["issue"]["number"] = 13; a2["issue"]["state"] = "closed"
    assert esegui(tmp_path, store, a2)[0] == "annullato"
    corr = manuali.carica_correzioni(tmp_path / "correzioni.json")
    assert corr["salame-x"]["dettagli"]["lotti"] == ["L3"]
    assert esegui(tmp_path, store, chiusa)[0] == "annullato"
    assert "salame-x" not in manuali.carica_correzioni(tmp_path / "correzioni.json")
    assert esegui(tmp_path, store, chiusa)[0] == "errore"                         # già annullata


def test_riepilogo_nome_confronta_la_denominazione_mostrata():
    from scraper.manuali import riepilogo
    prima = {"titolo": "Bulgur e Quinoa", "denominazione": "Prendi e Gusta"}
    righe = riepilogo(prima, {"titolo": "Bulgur e Quinoa", "denominazione": "Bulgur e Quinoa"})
    assert righe == ["- **Prodotto**: Prendi e Gusta → Bulgur e Quinoa"]
