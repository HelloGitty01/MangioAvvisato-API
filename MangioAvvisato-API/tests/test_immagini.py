import io
from pathlib import Path

from PIL import Image

from scraper import immagini, pagine
from scraper.pdfimmagini import estrai
from scraper.store import Store

FIXTURE = Path(__file__).parent / "fixtures" / "modello-con-foto.pdf"


def test_estrae_solo_le_foto_del_prodotto(tmp_path):
    # Nel PDF: due foto, un piccolo logo, una striscia di intestazione e un riquadro bianco.
    trovate = estrai(FIXTURE.read_bytes(), tmp_path, "mozzarella")
    assert [t["file"] for t in trovate] == [f"mozzarella_1-{trovate[0]['impronta'][:8]}.webp",
                                            f"mozzarella_2-{trovate[1]['impronta'][:8]}.webp"]
    for t in trovate:
        with Image.open(tmp_path / t["file"]) as img:
            assert img.format == "WEBP"
            assert (img.width, img.height) == (t["larghezza"], t["altezza"])
    assert trovate[0]["impronta"] != trovate[1]["impronta"]


def test_pdf_scansionato_non_da_foto(tmp_path):
    # Un PDF che è solo la scansione della pagina: l'immagine è il documento, non il prodotto.
    buf = io.BytesIO()
    Image.new("RGB", (600, 850), "white").save(buf, "PDF")
    assert estrai(buf.getvalue(), tmp_path, "scansione") == []


def test_foto_ritagliate_dalla_scansione_del_cartello(tmp_path):
    # Cartello stampato e scansionato: una sola immagine grande come la pagina,
    # con le scritte del modulo e, in basso, la foto del prodotto.
    from PIL import ImageDraw
    pagina = Image.new("RGB", (1170, 1420), "white")
    d = ImageDraw.Draw(pagina)
    for y in range(40, 850, 45):
        d.rectangle((30, y, 1140, y + 34), outline="black", width=2)
        d.text((45, y + 10), "Denominazione di vendita: CONFETTURA EXTRA DI ZUCCHINE", fill="black")
    foto = Image.new("RGB", (300, 380))
    px = foto.load()
    for x in range(300):
        for y in range(380):
            px[x, y] = (120 + x % 90, 90 + y % 120, (x * y) % 200)
    pagina.paste(foto, (260, 960))
    d.text((60, 1370), "Inserire immagine uno:", fill="black")
    buf = io.BytesIO()
    pagina.save(buf, "PDF", resolution=150)

    trovate = estrai(buf.getvalue(), tmp_path, "zucchine")
    assert len(trovate) == 1
    rapporto = trovate[0]["altezza"] / trovate[0]["larghezza"]
    assert 1.1 < rapporto < 1.4          # la foto (300x380), non il resto del cartello


def test_salva_sostituisce_le_immagini_precedenti(tmp_path):
    cartella = tmp_path / "immagini"
    cartella.mkdir()
    (cartella / "mozzarella_3.webp").write_bytes(b"vecchia")
    (cartella / "mozzarella-bis_1.webp").write_bytes(b"di un altro richiamo")
    risultato = immagini.salva(FIXTURE.read_bytes(), "mozzarella", cartella)
    nomi = [f"mozzarella_{n}-{r['impronta'][:8]}.webp" for n, r in enumerate(risultato, 1)]
    assert [r["file"] for r in risultato] == [f"immagini/{n}" for n in nomi]
    assert sorted(f.name for f in cartella.glob("*.webp")) == sorted(["mozzarella-bis_1.webp", *nomi])
    assert sorted(f.name for f in (cartella / "mini").glob("*.webp")) == sorted(nomi)
    assert risultato[0]["miniatura"] == f"immagini/mini/{nomi[0]}"
    # rifatta con foto diverse, i nomi vecchi spariscono (anche quelli senza impronta)
    (cartella / "mozzarella_2.webp").write_bytes(b"vecchia senza impronta")
    immagini.salva(FIXTURE.read_bytes(), "mozzarella", cartella)
    assert not (cartella / "mozzarella_2.webp").exists()
    with Image.open(cartella / "mini" / nomi[0]) as mini:
        assert max(mini.size) <= 160


def test_immagini_conservate_se_il_pdf_non_si_scarica(tmp_path):
    store = Store(tmp_path / "data")
    foto = [{"file": "immagini/a_1.webp", "impronta": "1"}]
    store.upsert({"id": "a", "url": "u", "immagini": foto})
    store.upsert({"id": "a", "url": "u"})                     # nuova elaborazione senza PDF
    assert store.items["a"]["immagini"] == foto
    store.upsert({"id": "a", "url": "u", "immagini": []})     # PDF letto: nessuna foto
    assert store.items["a"]["immagini"] == []


def _richiamo(rid, impronte):
    return {
        "id": rid, "tipo": "richiamo", "denominazione": "Mozzarella", "marca": "Caseificio",
        "data_pubblicazione": "2026-11-20", "fonti": ["ministero"],
        "immagini": [{"file": f"immagini/{rid}_{n}.webp", "larghezza": 640, "altezza": 480, "impronta": imp}
                     for n, imp in enumerate(impronte, start=1)],
    }


def test_pagina_mostra_le_foto_e_nasconde_i_loghi_ripetuti(tmp_path):
    items = [_richiamo(f"r{n}", ["logo"]) for n in range(immagini.RIPETIZIONI_LOGO)]
    items.append(_richiamo("con-foto", ["logo", "prodotto"]))
    escluse = immagini.impronte_ripetute(items)
    assert escluse == {"logo"}

    html = pagine.pagina_richiamo(items[-1], {}, escluse)
    assert 'src="../immagini/con-foto_2.webp"' in html
    assert "con-foto_1.webp" not in html
    assert 'width="640" height="480"' in html
    assert 'og:image" content="https://mangioavvisato.it/immagini/con-foto_2.webp"' in html

    senza = pagine.pagina_richiamo(items[0], {}, escluse)
    assert 'class="foto"' not in senza
    assert "icona-192.png" in senza


def test_segnaposto_e_miniature_negli_elenchi(tmp_path):
    con = _richiamo("con-foto", ["prodotto"])
    con["immagini"][0]["miniatura"] = "immagini/mini/con-foto_1.webp"
    senza = {**_richiamo("senza-foto", []), "data_pubblicazione": "2026-11-19"}

    assert "Immagine del prodotto non disponibile" in pagine.pagina_richiamo(senza, {})
    assert "Immagine del prodotto non disponibile" not in pagine.pagina_richiamo(con, {})

    voce = pagine.voce_elenco(con)
    assert 'src="../immagini/mini/con-foto_1.webp"' in voce and 'alt=""' in voce
    # miniatura per le righe del telefono, foto più grande per le schede del computer
    assert 'srcset="../immagini/mini/con-foto_1.webp 160w, ../immagini/con-foto_1.webp 640w"' in voce
    assert 'class="didascalia">Foto non presente nell’avviso ufficiale<' in pagine.voce_elenco(senza)

    out = tmp_path / "public"
    out.mkdir()
    pagine.genera_sito([con, senza], out, "2026-12-03")
    import json
    indice = {v[0]: v for v in json.loads((out / "cerca.json").read_text(encoding="utf-8"))}
    assert indice["con-foto"][5] == ["immagini/mini/con-foto_1.webp", 160, "immagini/con-foto_1.webp", 640]
    assert indice["senza-foto"][5] == ""
    assert (out / "schede.css").exists()
    assert "__ICONA__" not in (out / "cerca.js").read_text(encoding="utf-8")
    assert "con-foto_1.webp" in (out / "richiami" / "index.html").read_text(encoding="utf-8")


def test_strisce_riunite_in_una_foto():
    # Foto salvata in 4 strisce orizzontali, accanto a un logo staccato: le strisce si uniscono.
    from scraper.pdfimmagini import riunisci_strisce
    strisce = [[37, 598 + 40 * k, 192, 638 + 40 * k, 1171, 298] for k in range(4)]
    logo = [400, 100, 440, 140, 64, 64]
    assert sorted(riunisci_strisce(strisce + [logo])) == [[37, 598, 192, 758, 1171, 1192], logo]


def test_api_con_foto_e_miniatura_senza_loghi(tmp_path):
    import json
    from scraper.store import build_public
    store = Store(tmp_path / "data")
    for n in range(immagini.RIPETIZIONI_LOGO):
        store.upsert({**_richiamo(f"r{n}", ["logo"]), "url": f"u{n}"})
    con = _richiamo("con-foto", ["logo", "prodotto"])
    con["immagini"][1]["miniatura"] = "immagini/mini/con-foto_2.webp"
    store.upsert({**con, "url": "u"})
    store.save()
    build_public(store, tmp_path / "public")
    v2 = tmp_path / "public" / "v2"
    sintesi = {s["id"]: s for s in json.loads((v2 / "richiami.json").read_text(encoding="utf-8"))}
    assert sintesi["con-foto"]["miniatura"] == "immagini/mini/con-foto_2.webp"
    assert "miniatura" not in sintesi["r0"]
    dettaglio = json.loads((v2 / "richiami" / "con-foto.json").read_text(encoding="utf-8"))
    assert [f["file"] for f in dettaglio["immagini"]] == ["immagini/con-foto_2.webp"]


def test_badge_della_fonte():
    ministero = _richiamo("m", [])
    catena = {**_richiamo("c", []), "fonti": ["esselunga"], "catene": ["Esselunga"]}
    entrambi = {**_richiamo("e", []), "fonti": ["ministero", "conad"], "catene": ["Conad"]}
    assert '<ul class="fonti-scheda" aria-label="Fonte"><li>Ministero</li></ul>' in pagine.voce_elenco(ministero)
    assert '<li class="catena">Esselunga</li>' in pagine.voce_elenco(catena) and "Ministero" not in pagine.voce_elenco(catena)
    assert pagine.fonti_brevi(entrambi) == ["Ministero", "Conad"]


def test_pdf_non_scaricato_non_svuota_i_dettagli():
    import types
    import pytest
    from scraper import main as m
    from scraper.fetch import BlockedError
    html = (Path(__file__).parent / "fixtures" / "dettaglio.html").read_text(encoding="utf-8")
    url = "https://www.salute.gov.it/new/it/ext-avviso-sicurezza-alimentare/prova-x/"

    class Fetcher:
        def __init__(self, errore): self.errore = errore
        def get(self, u):
            if u == url:
                return types.SimpleNamespace(text=html, content=b"")
            raise self.errore

    precedente = {"id": "prova-x", "dettagli": {"lotti": ["L1"]}}
    # blocco anti-bot su un richiamo già in archivio: errore, il record resta com'è
    with pytest.raises(BlockedError):
        m.process(Fetcher(BlockedError("bloccato")), url, None, None, precedente)
    # altro errore: si tengono i dettagli già in archivio
    item = m.process(Fetcher(RuntimeError("404")), url, None, None, precedente)
    assert item["dettagli"] == {"lotti": ["L1"]}
    # richiamo nuovo: si salva senza dettagli e si riprova alla prossima esecuzione
    nuovo = m.process(Fetcher(BlockedError("bloccato")), url, None, None, None)
    assert nuovo["dettagli"] == {} and nuovo["versione_parser"] == 0


IMMAGINI = Path(__file__).parent / "fixtures" / "immagini"


def test_scarta_stemmi_e_ritagli_del_modulo():
    from PIL import Image

    from scraper.pdfimmagini import scarto
    # lo stemma della Repubblica del modello, anche in grigio
    assert scarto(Image.open(IMMAGINI / "stemma-grigio.webp")) == "logo"
    # un pezzo del modulo con i campi azzurri e le scritte
    assert scarto(Image.open(IMMAGINI / "ritaglio-modulo.webp")) == "documento"
    # le foto vere restano, anche su fondo bianco
    assert scarto(Image.open(IMMAGINI / "farina-sacchetto.webp")) is None
    assert scarto(Image.open(IMMAGINI / "bottiglia-fondo-bianco.webp")) is None


def test_foto_scartate_non_si_mostrano():
    from scraper.immagini import da_mostrare
    item = {"immagini": [{"file": "immagini/a_1.webp", "impronta": "1", "scarto": "logo"},
                         {"file": "immagini/a_2.webp", "impronta": "2"}]}
    assert [im["file"] for im in da_mostrare(item, set())] == ["immagini/a_2.webp"]
