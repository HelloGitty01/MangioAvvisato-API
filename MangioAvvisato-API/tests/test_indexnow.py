from pathlib import Path

from scraper import indexnow

XML = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://mangioavvisato.it/</loc><lastmod>2026-12-08</lastmod></url>
<url><loc>https://mangioavvisato.it/richiamo/a.html</loc><lastmod>2026-12-01</lastmod></url>
<url><loc>https://mangioavvisato.it/richiamo/b.html</loc><lastmod>2026-12-08</lastmod></url>
</urlset>
"""


def test_solo_pagine_nuove_o_cambiate():
    nuova = indexnow.voci_sitemap(XML)
    online = {"https://mangioavvisato.it/": "2026-12-07", "https://mangioavvisato.it/richiamo/a.html": "2026-12-01"}
    assert indexnow.da_inviare(nuova, online) == ["https://mangioavvisato.it/", "https://mangioavvisato.it/richiamo/b.html"]
    assert len(indexnow.da_inviare(nuova, None)) == 3


def test_la_chiave_e_pubblicata_sul_sito():
    file = Path(__file__).parent.parent / "static" / f"{indexnow.CHIAVE}.txt"
    assert file.read_text(encoding="utf-8").strip() == indexnow.CHIAVE


def test_prepara_con_tutte_e_invia_senza_elenco(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "public").mkdir()
    (tmp_path / "public" / "sitemap.xml").write_text(XML, encoding="utf-8")
    assert len(indexnow.prepara(tmp_path / "public", tutte=True)) == 3
    assert len((tmp_path / "indexnow.txt").read_text().split()) == 3
    (tmp_path / "indexnow.txt").unlink()
    assert indexnow.invia() == 0
