// MangioAvvisato: raccoglie la pagina "Allerte e richiami" di Esselunga dal browser
// di chi la sta guardando e scarica un file da caricare nella cartella manuale/ del
// repository (vedi scraper/manuale.py). Si usa come segnalibro: strumenti/esselunga.html.
(async () => {
  const NOTI = "https://mangioavvisato.it/v2/noti/esselunga.json";
  // GitHub accetta file fino a 25 MB: si resta sotto i 18 MB (PDF in base64 + pagina).
  const MAX_BYTE = 18 * 1024 * 1024;
  // Se non si riesce a chiedere a MangioAvvisato quali avvisi ha già (il sito Esselunga
  // può vietarlo), si prendono solo i più recenti, che sono in cima alla pagina.
  const MAX_SENZA_ARCHIVIO = 8;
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
  // Avvisi già noti a MangioAvvisato (in archivio o scartati): non si rimandano.
  // Se la richiesta non passa (il sito Esselunga può vietarla) archivio resta null.
  let archivio = null;
  try {
    const r = await fetch(NOTI, { cache: "no-store" });
    if (r.ok) archivio = new Set(await r.json());
  } catch (e) { archivio = null; }
  const giaNoto = (u) => archivio !== null && archivio.has(id(u));
  const base64 = (buf) => {
    const b = new Uint8Array(buf);
    let s = "";
    for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode.apply(null, b.subarray(i, i + 32768));
    return btoa(s);
  };
  const pdf = {};
  let noti = 0, errori = 0, esclusi = 0;
  let byte = document.documentElement.outerHTML.length;
  for (const u of pdfUrl) {
    if (giaNoto(u)) { noti++; continue; }
    if (archivio === null && Object.keys(pdf).length >= MAX_SENZA_ARCHIVIO) { esclusi++; continue; }
    try {
      const r = await fetch(u, { credentials: "include" });
      if (!r.ok) { errori++; continue; }
      const b64 = base64(await r.arrayBuffer());
      if (byte + b64.length > MAX_BYTE) { esclusi++; continue; }
      pdf[u] = b64;
      byte += b64.length;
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
  alert("MangioAvvisato: " + pdfUrl.length + " avvisi nella pagina, " + noti + " già noti, "
    + Object.keys(pdf).length + " PDF raccolti (" + (byte / 1048576).toFixed(1) + " MB)"
    + (errori ? ", " + errori + " non scaricati" : "")
    + (esclusi ? ", " + esclusi + " più vecchi lasciati fuori per stare sotto il limite di GitHub" : "")
    + (archivio === null ? "\n(Elenco di MangioAvvisato non raggiungibile: presi solo i più recenti)" : "")
    + (Object.keys(pdf).length ? "" : "\nNessun richiamo nuovo: il file serve comunque a dire che la pagina è stata controllata")
    + ".\n\nOra carica il file " + nome + " su GitHub, nella cartella manuale.");
})();
