from pathlib import Path

from scraper import pagine


def _richiamo(**extra):
    base = {
        "id": "mozzarella-prova",
        "tipo": "richiamo",
        "titolo": "Mozzarella di prova",
        "denominazione": "Mozzarella di prova",
        "marca": "CASEIFICIO <ESEMPIO>",
        "data_pubblicazione": "2026-11-20",
        "categoria_rischio": "microbiologico",
        "fonti": ["ministero"],
        "fonti_dettaglio": [{"id": "ministero", "nome": "Ministero della Salute", "url": "https://www.salute.gov.it/x"}],
        "dettagli": {
            "lotti": ["L123"],
            "motivo_esteso": "PRESENZA DI LISTERIA MONOCYTOGENES",
            "avvertenze": "NON CONSUMARE IL PRODOTTO Inserire immagine uno: Inserire immagine due",
        },
    }
    base.update(extra)
    return base


def test_pagina_richiamo_contenuti_e_pulizia():
    html = pagine.pagina_richiamo(_richiamo(), {})
    assert "<title>Richiamo: Mozzarella di prova – CASEIFICIO &lt;ESEMPIO&gt; | MangioAvvisato</title>" in html
    assert "Presenza di listeria monocytogenes" in html   # maiuscolo trasformato
    assert "Inserire immagine" not in html
    assert "L123" in html
    assert pagine.PLAY_STORE in html
    assert 'rel="canonical" href="https://mangioavvisato.it/richiamo/mozzarella-prova.html"' in html


def test_genera_sito_scrive_pagine_elenchi_e_sitemap(tmp_path: Path):
    revoca = _richiamo(id="revoca-mozzarella", tipo="revoca", revoca_di="mozzarella-prova", data_pubblicazione="2026-11-25")
    orig = _richiamo(revocato_da="revoca-mozzarella", revocato_il="2026-11-25")
    n = pagine.genera_sito([revoca, orig], tmp_path, "2026-12-01")
    assert n == 2
    assert (tmp_path / "richiamo" / "mozzarella-prova.html").exists()
    assert "vedi la revoca" in (tmp_path / "richiamo" / "mozzarella-prova.html").read_text()
    assert (tmp_path / "richiami" / "2026-11.html").exists()
    sitemap = (tmp_path / "sitemap.xml").read_text()
    assert "richiamo/revoca-mozzarella.html" in sitemap and "<lastmod>2026-11-25</lastmod>" in sitemap
    assert "Sitemap:" in (tmp_path / "robots.txt").read_text()


def test_home_numeri_schede_e_guida(tmp_path: Path):
    import shutil
    shutil.copy(Path(__file__).parent.parent / "static" / "index.html", tmp_path / "index.html")
    recente = _richiamo(id="recente", data_pubblicazione="2026-11-20", categoria_rischio="microbiologico")
    catena = _richiamo(id="da-catena", data_pubblicazione="2026-10-01", fonti=["ministero", "selex"], categoria_rischio="chimico")
    vecchio = _richiamo(id="vecchio", data_pubblicazione="2025-03-01")
    revoca = _richiamo(id="revoca-x", tipo="revoca", data_pubblicazione="2026-11-25")
    pagine.genera_sito([revoca, recente, catena, vecchio], tmp_path, "2026-12-01", "2026-12-01T10:12:46+00:00")
    home = (tmp_path / "index.html").read_text()
    assert "il 1 dicembre alle 11:12" in home                   # ora del controllo, in ora italiana
    assert "<!--" not in home                                   # tutti i segnaposto sostituiti
    assert 'class="cifra">2</span><span>richiami alimentari nel 2026' in home
    assert 'class="cifra">1</span><span>richiami negli ultimi 30 giorni' in home
    assert 'class="cifra">3</span><span>richiami in archivio dal 2017, più 1 revoche' in home
    assert home.index("negli ultimi 30 giorni") < home.index("richiami alimentari nel 2026")
    assert 'id="tab-catene"' in home and "da-catena.html" in home.split('id="tab-catene"')[1].split("</ul>\n")[0]
    assert "revoca-x.html" in home.split('id="tab-revoche"')[1]
    assert 'href="guida/rischi.html#microbiologico"' in home and 'href="guida/cosa-fare.html"' in home
    assert "fare sempre riferimento" in home and "fa fede" not in home.lower()
    # pagine della guida, con le ancore dei rischi, e nella sitemap
    rischi = (tmp_path / "guida" / "rischi.html").read_text()
    assert 'id="microbiologico"' in rischi and 'id="allergeni"' in rischi and "<strong>Salmonella</strong>" in rischi
    assert "guida/ritiro-o-richiamo.html" in (tmp_path / "sitemap.xml").read_text()
