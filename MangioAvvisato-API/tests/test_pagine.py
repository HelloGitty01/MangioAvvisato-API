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
    assert 'rel="canonical" href="https://hellogitty01.github.io/MangioAvvisato-API/richiamo/mozzarella-prova.html"' in html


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
