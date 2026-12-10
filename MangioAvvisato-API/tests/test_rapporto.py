from scraper import rapporto


def _r(id_, data, cat="microbiologico", marca="", motivo=None, tipo="richiamo", nome="Salame"):
    item = {"id": id_, "tipo": tipo, "data_pubblicazione": data, "categoria_rischio": cat, "marca": marca,
            "denominazione": nome, "dettagli": {}}
    if motivo:
        item["dettagli"]["motivo_esteso"] = motivo
    return item


def test_statistiche_e_casi():
    items = [_r(f"a{n}", f"2026-06-{10 + n:02d}", "fisico", "ACME SRL") for n in range(9)]
    items += [_r("b", "2026-02-03", motivo="Presenza di Listeria monocytogenes", nome="Mozzarella"),
              _r("c", "2025-02-03"), _r("d", "2025-09-01"), _r("r", "2026-03-01", tipo="revoca")]
    s = rapporto.statistiche(items, 2026)
    assert s["n"] == 10 and s["revoche"] == 1 and s["mesi"][6] == 9
    assert s["pericoli"]["Listeria"] == 1 and s["con_motivo_preciso"] == 1
    assert s["prodotti"]["Carne e salumi"] == 9 and s["prodotti"]["Latte e formaggi"] == 1
    assert [(c["marca"], c["n"]) for c in s["casi"]] == [("ACME SRL", 9)]
    # stesso periodo dell'anno prima: il richiamo di settembre 2025 non conta fino al 18 giugno
    assert rapporto.statistiche(items, 2025, "06-18")["n"] == 1


def test_pagine_generate(tmp_path):
    items = [_r(f"a{n}", f"2026-0{1 + n % 9}-1{n % 9}", marca="ACME") for n in range(30)]
    items += [_r(f"p{n}", f"2025-0{1 + n % 9}-15") for n in range(20)]
    url = rapporto.genera(items, tmp_path, "2026-12-09")
    assert [u.rsplit("/", 1)[1] for u, _ in url] == ["2025.html", "2026.html", "index.html"]
    html = (tmp_path / "rapporto" / "2026.html").read_text(encoding="utf-8")
    assert "I richiami alimentari in Italia nel 2026" in html and "stesso periodo del 2025" in html
    assert "© " not in html or "Hopthop Studio" in html
    assert (tmp_path / "rapporto.css").exists()


def test_nome_marchio():
    assert rapporto._nome_marchio("CASCINA BALCARINO") == "Cascina Balcarino"
    assert rapporto._nome_marchio("G.B. AMBROSOLI SPA") == "G.B. Ambrosoli SPA"
    assert rapporto._nome_marchio("Nestlè Italiana SpA") == "Nestlè Italiana SpA"


def test_cambio_anno_chiude_il_rapporto(tmp_path):
    items = [_r(f"a{n}", f"2026-0{1 + n % 9}-1{n % 9}") for n in range(20)]
    items += [_r(f"p{n}", f"2025-0{1 + n % 9}-15") for n in range(10)]
    rapporto.genera(items, tmp_path, "2026-12-31")
    assert "dati parziali" in (tmp_path / "rapporto" / "2026.html").read_text(encoding="utf-8")
    # il 1° gennaio il 2026 diventa un anno completo, da solo
    url = rapporto.genera(items, tmp_path, "2027-01-01")
    html = (tmp_path / "rapporto" / "2026.html").read_text(encoding="utf-8")
    assert "parziale" not in html and "Dal 1° gennaio al 31 dicembre 2026" in html
    assert "parziale" not in (tmp_path / "rapporto" / "index.html").read_text(encoding="utf-8")
    assert not any(u.endswith("2027.html") for u, _ in url)   # il 2027 compare col primo richiamo


def test_contati_solo_i_richiami_del_ministero():
    items = [_r("m", "2026-03-01"), {**_r("mc", "2026-03-02"), "fonti": ["ministero", "conad"]},
             {**_r("c", "2026-03-03"), "fonti": ["conad"], "catene": ["Conad"]}]
    s = rapporto.statistiche(items, 2026)
    assert s["n"] == 2 and [i["id"] for i in s["solo_catene"]] == ["c"]


def test_link_al_pdf_e_piede(tmp_path):
    items = [_r(f"a{n}", f"2026-0{1 + n % 9}-1{n % 9}") for n in range(10)]
    rapporto.genera(items, tmp_path, "2026-12-09")
    html = (tmp_path / "rapporto" / "2026.html").read_text(encoding="utf-8")
    assert 'href="2026.pdf"' in html and 'name="piede-pdf"' in html and "dati parziali al" in html
