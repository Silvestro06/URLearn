// Pagina Cronologia (cronologia.html): a sinistra l'elenco con i filtri, a destra l'analisi scelta.
// RF-12 filtri e pagine, RF-13 dettaglio completo, RF-15 eliminazione.
// Usa comune.js e spiegazione.js, caricati prima di questo file.

const PER_PAGINA = 8;
const SCHERMO_LARGO = window.matchMedia("(min-width: 64.01rem)"); // elenco e analisi affiancati

const boxErrore = document.getElementById("messaggio-errore");
const annuncio = document.getElementById("annuncio");
const contenitore = document.getElementById("contenuto");
const moduloFiltri = document.getElementById("modulo-filtri");
const sceltaDate = document.getElementById("scelta-date");
const titoloElenco = document.getElementById("titolo-elenco");
const riepilogo = document.getElementById("riepilogo");
const lista = document.getElementById("lista");
const paginazione = document.getElementById("paginazione");
const paginaPrecedente = document.getElementById("pagina-precedente");
const paginaSuccessiva = document.getElementById("pagina-successiva");
const pulsanteSvuota = document.getElementById("pulsante-svuota");
const testaDettaglio = document.getElementById("dettaglio-testa");
const boxRisultato = document.getElementById("risultato");

// Lo "stato" della pagina: che pagina dell'elenco si vede, quali analisi, quale è aperta
let paginaCorrente = 1;
let vociMostrate = [];
let analisiAperta = null;
// Quante volte abbiamo chiesto un elenco e un'analisi: se arrivano due risposte, conta solo quella dell'ultima richiesta
let richiesteElenco = 0;
let richiesteAnalisi = 0;

function mostraErrore(testo) {
  boxErrore.replaceChildren(icona("attenzione"), testo);
  boxErrore.hidden = false;
}

// Messaggio visibile e letto dai lettori di schermo. Lo svuotiamo prima di riscriverlo:
// così viene letto anche se è uguale al precedente.
function annuncia(testo) {
  annuncio.textContent = "";
  setTimeout(() => { annuncio.textContent = testo; }, 100);
}

// ---------------------------------------------------------------- Filtri (RF-12)

// L'istante in cui INIZIA un giorno, nell'ora del tuo computer, nel formato che il server capisce.
// giorniDopo = 1 dà l'inizio del giorno successivo.
function inizioDelGiorno(data, giorniDopo = 0) {
  return new Date(data.getFullYear(), data.getMonth(), data.getDate() + giorniDopo).toISOString();
}

function giornoScelto(campo) { // "2026-12-23" -> una data (nei Date i mesi partono da 0)
  const [anno, mese, giorno] = campo.value.split("-").map(Number);
  return anno ? new Date(anno, mese - 1, giorno) : null;
}

function leggiFiltri() {
  const scelte = new FormData(moduloFiltri);
  const filtri = { verdetto: scelte.get("verdetto") };
  const periodo = scelte.get("periodo");
  if (periodo === "date") {
    const dal = giornoScelto(document.getElementById("filtro-dal"));
    const al = giornoScelto(document.getElementById("filtro-al"));
    if (dal) filtri.dal = inizioDelGiorno(dal);
    if (al) filtri.al = inizioDelGiorno(al, 1); // "al 9" vuol dire fino all'inizio del 10
  } else if (periodo !== "sempre") {
    filtri.dal = inizioDelGiorno(new Date(), 1 - Number(periodo)); // 7 giorni = oggi e i 6 precedenti
  }
  return filtri;
}

const filtriAttivi = () => Object.values(leggiFiltri()).some(Boolean);

// Su uno schermo largo i filtri sono sempre aperti; sul telefono si aprono toccando "Filtra l'elenco"
const aprifiltri = () => { document.getElementById("filtri").open = SCHERMO_LARGO.matches; };
SCHERMO_LARGO.addEventListener("change", aprifiltri);
aprifiltri();

moduloFiltri.addEventListener("change", async () => {
  sceltaDate.hidden = new FormData(moduloFiltri).get("periodo") !== "date";
  const { dal, al } = leggiFiltri();
  if (dal && al && dal >= al) {
    mostraErrore("Il giorno iniziale deve venire prima di quello finale, o essere lo stesso.");
    return;
  }
  paginaCorrente = 1;
  await caricaElenco();
  await allineaDettaglio();
});
moduloFiltri.addEventListener("submit", (evento) => evento.preventDefault());

// ---------------------------------------------------------------- Elenco

function testoRiepilogo(totale) {
  if (totale === 0) return filtriAttivi() ? "Nessuna analisi con questi filtri" : "Non c'è ancora nessuna analisi";
  return totale === 1 ? "1 analisi" : `${totale} analisi`;
}

function disegnaElenco(dati) {
  lista.replaceChildren();
  let gruppo = null;
  let giornoGruppo = "";
  for (const voce of dati.voci) { // le voci arrivano dalla più recente: un titolo a ogni cambio di giorno
    const giorno = nomeDelGiorno(voce.creata_il);
    if (giorno !== giornoGruppo) {
      gruppo = crea("div", "giorno", crea("h3", "", giorno));
      lista.append(gruppo);
      giornoGruppo = giorno;
    }
    const collegamento = creaVoce(voce);
    collegamento.dataset.id = voce.id;
    collegamento.addEventListener("click", (evento) => {
      if (evento.ctrlKey || evento.metaKey || evento.shiftKey) return; // aprire in un'altra scheda funziona ancora
      evento.preventDefault();
      window.history.pushState(null, "", collegamento.href);
      apriAnalisi(voce.id);
    });
    gruppo.append(collegamento);
  }
  riepilogo.textContent = testoRiepilogo(dati.totale);
  paginazione.hidden = dati.pagine <= 1;
  document.getElementById("pagina-corrente").textContent = `${dati.pagina} di ${dati.pagine}`;
  paginaPrecedente.disabled = dati.pagina <= 1;
  paginaSuccessiva.disabled = dati.pagina >= dati.pagine;
  const vuota = dati.totale === 0 && !filtriAttivi(); // non c'è niente da filtrare o da eliminare
  moduloFiltri.hidden = vuota;
  pulsanteSvuota.hidden = vuota;
  segnaAperta();
}

function segnaAperta() {
  for (const voce of lista.querySelectorAll(".voce")) {
    if (Number(voce.dataset.id) === analisiAperta) voce.setAttribute("aria-current", "true");
    else voce.removeAttribute("aria-current");
  }
}

async function caricaElenco() {
  const parametri = new URLSearchParams({ pagina: paginaCorrente, per_pagina: PER_PAGINA });
  for (const [nome, valore] of Object.entries(leggiFiltri())) if (valore) parametri.set(nome, valore);
  const richiesta = ++richiesteElenco;
  const { ok, dati } = await chiediAlServer(`/api/history?${parametri}`);
  if (richiesta !== richiesteElenco) return; // nel frattempo i filtri sono cambiati di nuovo
  if (!ok) { mostraErrore(dati.errore); return; }
  boxErrore.hidden = true;
  // Se la pagina è rimasta vuota (abbiamo eliminato l'unica voce dell'ultima pagina), torniamo indietro di una
  if (dati.voci.length === 0 && paginaCorrente > 1) {
    paginaCorrente = Math.max(1, Math.min(paginaCorrente - 1, dati.pagine));
    await caricaElenco();
    return;
  }
  vociMostrate = dati.voci;
  disegnaElenco(dati);
}

async function cambiaPagina(passo) {
  paginaCorrente += passo;
  await caricaElenco();
  titoloElenco.focus();
  await allineaDettaglio();
}
paginaPrecedente.addEventListener("click", () => cambiaPagina(-1));
paginaSuccessiva.addEventListener("click", () => cambiaPagina(1));

// ---------------------------------------------------------------- L'analisi scelta (RF-13)

function chiudiAnalisi() {
  analisiAperta = null;
  contenitore.classList.remove("con-dettaglio");
  testaDettaglio.hidden = true;
  segnaAperta();
  let [titolo, testo] = ["Scegli un'analisi dall'elenco", "Vedrai il verdetto, le parti evidenziate e la spiegazione completa."];
  if (vociMostrate.length === 0) {
    [titolo, testo] = filtriAttivi()
      ? ["Qui non c'è niente da mostrare", "Per rivedere tutte le analisi scegli «Tutte» e «Sempre»."]
      : ["Qui troverai le tue analisi", "Ogni messaggio o link che controlli resta qui per 90 giorni, con la sua spiegazione."];
  }
  boxRisultato.replaceChildren(crea("div", "vuoto", creaImmagine("img/lezioni/caso_mamma.svg"),
    crea("h2", "", titolo), crea("p", "", testo)));
}

// Elenco e analisi affiancati devono parlare della stessa cosa: se un filtro o un cambio di pagina nasconde l'analisi
// aperta, si apre la prima dell'elenco. Così "Elimina questa analisi" non riguarda mai una voce che non si vede.
async function allineaDettaglio() {
  if (!SCHERMO_LARGO.matches || vociMostrate.some((voce) => voce.id === analisiAperta)) return;
  window.history.replaceState(null, "", "cronologia.html");
  if (vociMostrate.length > 0) await apriAnalisi(vociMostrate[0].id, false);
  else chiudiAnalisi();
}

async function apriAnalisi(id, spostaAttenzione = true) {
  const richiesta = ++richiesteAnalisi;
  const { ok, stato, dati } = await chiediAlServer(`/api/analyses/${id}`);
  if (richiesta !== richiesteAnalisi) return; // nel frattempo è stata scelta un'altra analisi
  if (!ok) {
    chiudiAnalisi();
    mostraErrore(stato === 404 ? "Questa analisi non c'è più: forse è stata eliminata, ha più di 90 giorni "
      + "oppure è stata fatta da un altro browser." : dati.errore);
    return;
  }
  boxErrore.hidden = true;
  analisiAperta = dati.id;
  contenitore.classList.add("con-dettaglio");
  segnaAperta();
  testaDettaglio.hidden = false;
  document.getElementById("dettaglio-data").textContent =
    `Analisi del ${formattaData(dati.creata_il).replace(", ", ", ore ")}`;
  disegnaRisultato(boxRisultato, dati, 2); // in spiegazione.js: lo stesso disegno della pagina Analizza
  if (!spostaAttenzione) return;
  const inizio = document.getElementById("dettaglio");
  if (inizio.getBoundingClientRect().top < 0 || !SCHERMO_LARGO.matches) inizio.scrollIntoView({ behavior: "instant" });
  document.getElementById("titolo-risultato").focus({ preventScroll: true });
}

document.getElementById("torna-elenco").addEventListener("click", () => {
  const precedente = analisiAperta;
  window.history.pushState(null, "", "cronologia.html");
  chiudiAnalisi();
  lista.querySelector(`[data-id="${precedente}"]`)?.focus(); // si riparte dalla voce che si stava guardando
});

// ---------------------------------------------------------------- Eliminazione (RF-15)

document.getElementById("pulsante-elimina").addEventListener("click", async () => {
  const id = analisiAperta;
  const conferma = await chiediConferma("Eliminare questa analisi?", "L'operazione non si può annullare.", "Elimina");
  if (!conferma) return;
  const { ok, stato, dati } = await chiediAlServer(`/api/analyses/${id}`, { method: "DELETE" });
  if (!ok && stato !== 404) { mostraErrore(dati.errore); return; } // 404 = era già stata eliminata: va bene lo stesso
  annuncia("Analisi eliminata.");
  window.history.replaceState(null, "", "cronologia.html");
  chiudiAnalisi();
  await caricaElenco();
  await allineaDettaglio();
  titoloElenco.focus(); // il pulsante premuto non c'è più: l'attenzione va sull'elenco
});

pulsanteSvuota.addEventListener("click", async () => {
  const conferma = await chiediConferma("Eliminare tutta la cronologia?",
    "Cancelliamo tutte le tue analisi, anche quelle nascoste dai filtri. L'operazione non si può annullare.", "Elimina tutto");
  if (!conferma) return;
  const { ok, dati } = await chiediAlServer("/api/history", { method: "DELETE" });
  if (!ok) { mostraErrore(dati.errore); return; }
  annuncia(dati.eliminate === 1 ? "Eliminata 1 analisi: la cronologia è vuota."
    : `Eliminate ${dati.eliminate} analisi: la cronologia è vuota.`);
  window.history.replaceState(null, "", "cronologia.html");
  moduloFiltri.reset();
  sceltaDate.hidden = true;
  paginaCorrente = 1;
  await caricaElenco();
  chiudiAnalisi();
  titoloElenco.focus();
});

// ---------------------------------------------------------------- All'apertura, e con Indietro e Avanti del browser

async function apriDaIndirizzo() {
  const id = Number(new URLSearchParams(window.location.search).get("id"));
  if (Number.isInteger(id) && id > 0) await apriAnalisi(id, false);
  else if (SCHERMO_LARGO.matches && vociMostrate.length > 0) await apriAnalisi(vociMostrate[0].id, false); // la più recente
  else chiudiAnalisi();
}
window.addEventListener("popstate", apriDaIndirizzo);
caricaElenco().then(apriDaIndirizzo);
