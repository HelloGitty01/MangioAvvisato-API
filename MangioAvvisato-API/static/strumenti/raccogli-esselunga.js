// MangioAvvisato: raccoglie la pagina "Allerte e richiami" di Esselunga dal browser
// di chi la sta guardando e scarica un file da caricare nella cartella manuale/ del
// repository (vedi scraper/manuale.py). Si usa come segnalibro: strumenti/esselunga.html.
(async () => {
  const API = "https://mangioavvisato.it/v2/richiami/";
  const MAX_PDF = 40;
  if (!/esselunga\.it$/.test(location.hostname)) {
    alert("MangioAvvisato: apri prima la pagina Allerte e richiami di esselunga.it, poi clicca di nuovo il segnalibro.");
    return;
  }
  const link = [...document.querySelectorAll(".cmp-teaser a[href]")]
    .map((a) => a.href).filter((h) => /\.pdf(\?|$)/i.test(h));
  const pdfUrl = [...new Set(link)];
  if (!pdfUrl.length) {
    alert("MangioAvvisato: in questa pagina non trovo avvisi. Sei sulla pagina Allerte e richiami? Aspetta che sia caricata del tutto e riprova.");
    return;
  }
  // Stesso identificativo dello scraper (Connettore.id_avviso): esselunga-<nome del PDF>
  const id = (u) => {
    let coda = u.split("?")[0].replace(/\/+$/, "").split("/").pop().replace(/\.(html?|pdf|aspx)$/i, "");
    coda = coda.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
    return "esselunga-" + coda.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80);
  };
  const giaNoto = async (u) => {
    try { return (await fetch(API + id(u) + ".json", { cache: "no-store" })).ok; } catch (e) { return false; }
  };
  const base64 = (buf) => {
    const b = new Uint8Array(buf);
    let s = "";
    for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode.apply(null, b.subarray(i, i + 32768));
    return btoa(s);
  };
  const pdf = {};
  let noti = 0, errori = 0;
  for (const u of pdfUrl) {
    if (Object.keys(pdf).length >= MAX_PDF) break;
    if (await giaNoto(u)) { noti++; continue; }
    try {
      const r = await fetch(u, { credentials: "include" });
      if (!r.ok) { errori++; continue; }
      pdf[u] = base64(await r.arrayBuffer());
    } catch (e) { errori++; }
  }
  const ora = new Date();
  const dati = {
    catena: "esselunga", creato: ora.toISOString(), pagina: location.href,
    html: document.documentElement.outerHTML, pdf,
  };
  const nome = "esselunga-" + ora.toISOString().slice(0, 16).replace(/[:T]/g, "-") + ".json";
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(dati)], { type: "application/json" }));
  a.download = nome;
  document.body.appendChild(a);
  a.click();
  a.remove();
  alert("MangioAvvisato: " + pdfUrl.length + " avvisi nella pagina, " + noti + " già in archivio, "
    + Object.keys(pdf).length + " PDF raccolti" + (errori ? " (" + errori + " non scaricati)" : "")
    + ".\n\nOra carica il file " + nome + " su GitHub, nella cartella manuale.");
})();
