"""PDF dei rapporti annuali, scaricabili dalla pagina di ogni anno.

    python -m scraper.rapporto_pdf [cartella pubblicata]     # predefinita: public

Apre con Chromium (Playwright, già installato nel workflow) le pagine
rapporto/<anno>.html già generate e le stampa in rapporto/<anno>.pdf, con lo
stile di stampa di rapporto.css (niente menu, niente riquadro dell'app) e in
fondo a ogni foglio anno, data dei dati e indirizzo della pagina. Si rifanno
tutti a ogni pubblicazione: pochi secondi, e restano sempre allineati alle
pagine. Un errore non ferma la pubblicazione: al massimo manca il PDF.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

log = logging.getLogger("mangioavvisato.rapporto_pdf")

PIEDE = ('<div style="width:100%;font-family:Helvetica,Arial,sans-serif;font-size:7.5pt;color:#8A6A5C;'
         'padding:0 14mm;display:flex;justify-content:space-between">'
         '<span>{testo}</span><span>pagina <span class="pageNumber"></span> di <span class="totalPages"></span></span></div>')


def genera(public: Path) -> int:
    from playwright.sync_api import sync_playwright
    pagine = sorted((public / "rapporto").glob("[0-9][0-9][0-9][0-9].html"))
    fatti = 0
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page()
        for html in pagine:
            try:
                pg.goto(html.resolve().as_uri(), wait_until="load")
                pg.emulate_media(media="print")
                testo = pg.evaluate("document.querySelector('meta[name=piede-pdf]')?.content || 'MangioAvvisato'")
                pg.pdf(path=str(html.with_suffix(".pdf")), format="A4", print_background=True,
                       prefer_css_page_size=True, display_header_footer=True,
                       header_template="<div></div>", footer_template=PIEDE.format(testo=testo.replace("<", "&lt;")))
                fatti += 1
            except Exception as e:   # un anno andato storto non blocca gli altri
                log.warning("PDF di %s non generato: %s", html.name, e)
        browser.close()
    log.info("PDF dei rapporti: %d su %d", fatti, len(pagine))
    return fatti


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = sys.argv[1:] if argv is None else argv
    genera(Path(args[0]) if args else Path("public"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
