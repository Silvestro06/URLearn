// Pagina Cronologia (cronologia.html): elenco a pagine, filtri, eliminazione (RF-12, RF-15).
// Usa le funzioni di comune.js, caricato prima di questo file.

const PER_PAGINA = 10;

const moduloFiltri = document.getElementById("modulo-filtri");
const filtroVerdetto = document.getElementById("filtro-verdetto");
const filtroDal = document.getElementById("filtro-dal");
const filtroAl = document.getElementById("filtro-al");
const boxErrore = document.getElementById("messaggio-errore");
const riepilogo = document.getElementById("riepilogo");
const annuncio = document.getElementById("annuncio");
const titoloElenco = document.getElementById("titolo-elenco");
const lista = document.getElementById("lista-cronologia");
const paginazione = document.getElementById("paginazione");
const paginaPrecedente = document.getElementById("pagina-precedente");
const paginaSuccessiva = document.getElementById("pagina-successiva");
const testoPagina = document.getElementById("pagina-corrente");

// Lo "stato" della pagina: filtri scelti e pagina mostrata
let filtri = { verdetto: "", dal: "", al: "" };
let paginaCorrente = 1;

function mostraErrore(testo) {
  boxErrore.textContent = testo;
  boxErrore.hidden = false;
}

// Messaggio per chi usa un lettore di schermo (e visibile per tutti): "Analisi eliminata." ecc.
// Svuotiamo e riscriviamo: così il messaggio viene letto anche se è uguale al precedente.
function annuncia(testo) {
  annuncio.textContent = "";
  setTimeout(() => { annuncio.textContent = testo; }, 100);
}

// Un giorno scelto nel calendario ("2026-12-09") -> l'istante in cui quel giorno INIZIA
// nell'ora del tuo computer, nel formato che il server capisce (es. "2026-12-08T23:00:00.000Z").
// Con giorniDopo = 1 si ottiene l'inizio del giorno successivo.
function inizioDelGiorno(giorno, giorniDopo = 0) {
  const [anno, mese, numero] = giorno.split("-").map(Number);
  return new Date(anno, mese - 1, numero + giorniDopo).toISOString(); // nei Date i mesi partono da 0
}

function indirizzoRichiesta() {
  const parametri = new URLSearchParams({ pagina: paginaCorrente, per_pagina: PER_PAGINA });
  if (filtri.verdetto) parametri.set("verdetto", filtri.verdetto);
  if (filtri.dal) parametri.set("dal", inizioDelGiorno(filtri.dal));
  if (filtri.al) parametri.set("al", inizioDelGiorno(filtri.al, 1)); // "al 9" = fino all'inizio del 10
  return `/api/history?${parametri}`;
}

function filtriAttivi() {
  return Boolean(filtri.verdetto || filtri.dal || filtri.al);
}

function testoRiepilogo(totale) {
  if (totale === 0) {
    return filtriAttivi() ? "Nessuna analisi corrisponde ai filtri scelti."
      : "Non hai ancora fatto nessuna analisi (oppure le hai eliminate).";
  }
  const quante = totale === 1 ? "1 analisi trovata" : `${totale} analisi trovate`;
  return filtriAttivi() ? `${quante} con i filtri scelti.` : `${quante}.`;
}

function disegnaPagina(dati) {
  lista.replaceChildren();
  for (const voce of dati.voci) lista.append(creaVoceCronologia(voce, eliminaVoce));
  riepilogo.textContent = testoRiepilogo(dati.totale);

  paginazione.hidden = dati.pagine <= 1;
  testoPagina.textContent = `Pagina ${dati.pagina} di ${dati.pagine}`;
  paginaPrecedente.disabled = dati.pagina <= 1;
  paginaSuccessiva.disabled = dati.pagina >= dati.pagine;
}

async function caricaPagina() {
  const { ok, dati } = await chiediAlServer(indirizzoRichiesta());
  if (!ok) {
    mostraErrore(dati.errore);
    return;
  }
  boxErrore.hidden = true;
  // Se la pagina è rimasta vuota (es. abbiamo eliminato l'unica voce dell'ultima pagina),
  // torniamo indietro di una pagina
  if (dati.voci.length === 0 && paginaCorrente > 1) {
    paginaCorrente = Math.max(1, Math.min(paginaCorrente - 1, dati.pagine));
    await caricaPagina();
    return;
  }
  disegnaPagina(dati);
}

// ---------- Filtri ----------
moduloFiltri.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  if (filtroDal.value && filtroAl.value && filtroDal.value > filtroAl.value) {
    mostraErrore("Il giorno iniziale deve venire prima di quello finale (o essere lo stesso).");
    return;
  }
  filtri = { verdetto: filtroVerdetto.value, dal: filtroDal.value, al: filtroAl.value };
  paginaCorrente = 1;
  await caricaPagina();
});

document.getElementById("pulsante-azzera").addEventListener("click", async () => {
  moduloFiltri.reset(); // rimette i campi del modulo ai valori iniziali
  filtri = { verdetto: "", dal: "", al: "" };
  paginaCorrente = 1;
  await caricaPagina();
});

// ---------- Pagine ----------
paginaPrecedente.addEventListener("click", async () => {
  paginaCorrente -= 1;
  await caricaPagina();
});
paginaSuccessiva.addEventListener("click", async () => {
  paginaCorrente += 1;
  await caricaPagina();
});

// ---------- Eliminazione (RF-15) ----------
async function eliminaVoce(voce) {
  if (!confirm(`Vuoi eliminare l'analisi del ${formattaData(voce.creata_il)}? L'operazione non si può annullare.`)) {
    return;
  }
  const { ok, stato, dati } = await chiediAlServer(`/api/analyses/${voce.id}`, { method: "DELETE" });
  if (!ok && stato !== 404) { // 404 = era già stata eliminata (es. da un'altra scheda): va bene lo stesso
    mostraErrore(dati.errore);
    return;
  }
  annuncia("Analisi eliminata.");
  await caricaPagina();
  titoloElenco.focus(); // il pulsante premuto non esiste più: spostiamo l'attenzione sull'elenco
}

document.getElementById("pulsante-svuota").addEventListener("click", async () => {
  if (!confirm("Vuoi davvero eliminare TUTTE le tue analisi, anche quelle nascoste dai filtri? "
    + "L'operazione non si può annullare.")) {
    return;
  }
  const { ok, dati } = await chiediAlServer("/api/history", { method: "DELETE" });
  if (!ok) {
    mostraErrore(dati.errore);
    return;
  }
  annuncia(dati.eliminate === 0 ? "Non c'erano analisi da eliminare."
    : `Eliminate ${dati.eliminate} analisi. La tua cronologia ora è vuota.`);
  paginaCorrente = 1;
  await caricaPagina();
});

// ---------- All'apertura della pagina ----------
// Arriviamo qui dopo aver eliminato un'analisi dalla pagina di dettaglio? Lo diciamo.
if (new URLSearchParams(window.location.search).get("eliminata") === "1") {
  annuncia("Analisi eliminata.");
  window.history.replaceState(null, "", "cronologia.html"); // così ricaricando la pagina non lo ripete
}
caricaPagina();
