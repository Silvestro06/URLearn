// Pagina Analizza (analizza.html): il modulo, il risultato e le ultime analisi.
// Usa le funzioni di comune.js e spiegazione.js, caricati prima di questo file.
//
// La pagina ha due "viste": il modulo e il risultato. Quando c'è un risultato, il suo numero sta
// nell'indirizzo (analizza.html?id=12): così ricaricando la pagina, o tornando indietro da una
// lezione, il risultato è ancora lì.

const TITOLO_PAGINA = document.title;

const vistaModulo = document.getElementById("vista-modulo");
const vistaRisultato = document.getElementById("vista-risultato");
const modulo = document.getElementById("modulo-analisi");
const campoTesto = document.getElementById("campo-testo");
const campoUrl = document.getElementById("campo-url");
const pulsante = document.getElementById("pulsante-analizza");
const pulsanteRianalizza = document.getElementById("pulsante-rianalizza");
const boxErrore = document.getElementById("messaggio-errore");
const boxRisultato = document.getElementById("risultato");

let ultimaRichiesta = null; // cosa abbiamo chiesto l'ultima volta (serve per "Analizza di nuovo")

// ---------- Errori ----------
function mostraErrore(testo) {
  boxErrore.replaceChildren(icona("attenzione"), testo);
  boxErrore.hidden = false;
  boxErrore.scrollIntoView({ block: "center" });
}

// ---------- Passare dal modulo al risultato e viceversa ----------
function mostraModulo() {
  vistaRisultato.hidden = true;
  vistaModulo.hidden = false;
  boxRisultato.replaceChildren();
  document.title = TITOLO_PAGINA;
}

function mostraRisultato(dati, appenaFatta) {
  disegnaRisultato(boxRisultato, dati); // in spiegazione.js
  // RF-14: se il risultato viene dalla cronologia lo diciamo, e offriamo di rifare l'analisi
  const avviso = document.getElementById("avviso-cronologia");
  avviso.hidden = !(appenaFatta && dati.da_cronologia);
  document.getElementById("avviso-cronologia-testo").textContent =
    `Avevi già controllato questo contenuto il ${formattaData(dati.creata_il)}: ecco il risultato salvato.`;

  boxErrore.hidden = true;
  vistaModulo.hidden = true;
  vistaRisultato.hidden = false;
  document.title = `${dati.verdetto}: risultato dell'analisi – URLearn`;
  window.scrollTo({ top: 0, behavior: "instant" });
  document.getElementById("titolo-risultato").focus({ preventScroll: true });
}

// ---------- Invio dell'analisi ----------
async function inviaAnalisi(corpo) {
  const scritta = pulsante.querySelector("span");
  pulsante.disabled = true;
  pulsanteRianalizza.disabled = true;
  scritta.textContent = "Sto controllando…";

  const { ok, dati } = await chiediAlServer("/api/analyses", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(corpo),
  });

  pulsante.disabled = false;
  pulsanteRianalizza.disabled = false;
  scritta.textContent = "Analizza";
  if (!ok) {
    mostraModulo();
    mostraErrore(dati.errore);
    return;
  }
  window.history.pushState(null, "", `analizza.html?id=${dati.id}`);
  mostraRisultato(dati, true);
  caricaRecenti();
}

modulo.addEventListener("submit", (evento) => {
  evento.preventDefault(); // impedisce al browser di ricaricare la pagina
  const testo = campoTesto.value.trim();
  const url = campoUrl.value.trim();
  if (testo === "" && url === "") { // primo controllo veloce; quello vero lo fa il server (RF-03)
    mostraErrore("Incolla un messaggio, un link, oppure entrambi.");
    campoTesto.focus({ preventScroll: true });
    return;
  }
  ultimaRichiesta = { url: url || null, testo: testo || null };
  inviaAnalisi(ultimaRichiesta);
});

// "Analizza di nuovo" (RF-14): stessa richiesta, ma chiediamo al server di rifare l'analisi
pulsanteRianalizza.addEventListener("click", () => {
  if (ultimaRichiesta) inviaAnalisi({ ...ultimaRichiesta, forza_nuova: true });
});

document.getElementById("pulsante-nuova").addEventListener("click", () => {
  window.history.pushState(null, "", "analizza.html");
  modulo.reset();
  mostraModulo();
  campoTesto.focus();
});

// ---------- Esempi inventati, per provare senza avere un messaggio sospetto ----------
const ESEMPI = [
  ["SMS del pacco", "SpediVeloce: il tuo pacco è in giacenza per indirizzo incompleto. Paga 1,99 € di spese di "
    + "spedizione entro 24 ore per riprogrammare la consegna: https://spediveloce-consegna.xyz/pacco"],
  ["Email della banca", "Gentile cliente, il suo conto è stato sospeso per motivi di sicurezza. Per evitare il blocco "
    + "definitivo acceda entro 24 ore da https://banca-aurora-verifica.com/accesso e confermi i suoi dati."],
  ["Messaggio di un'amica", "Ciao Luca, domani ci vediamo alle 18 davanti alla biblioteca? Porto io gli appunti di "
    + "analisi. Se fai tardi scrivimi al 333 1234567. A presto, Sara"],
];
for (const [nome, testo] of ESEMPI) {
  document.getElementById("esempi").append(creaBottone("bottone-chiaro bottone-piccolo", "messaggio", nome, () => {
    campoTesto.value = testo;
    campoUrl.value = "";
    boxErrore.hidden = true;
    pulsante.focus();
  }));
}

// ---------- Le ultime analisi, accanto al modulo ----------
async function caricaRecenti() {
  const { ok, dati } = await chiediAlServer("/api/history?per_pagina=3");
  if (!ok) return; // se la cronologia non si carica, la pagina continua a funzionare lo stesso
  document.getElementById("recenti").replaceChildren(...dati.voci.map((voce) => creaVoce(voce, true)));
  document.getElementById("recenti-vuote").hidden = dati.totale > 0;
  const quante = document.getElementById("quante-analisi");
  quante.hidden = dati.totale === 0;
  quante.replaceChildren(String(dati.totale), crea("span", "solo-voce", dati.totale === 1 ? " analisi salvata" : " analisi salvate"));
}

// ---------- All'apertura della pagina, e quando si usano i pulsanti Indietro e Avanti del browser ----------
async function apriDaIndirizzo() {
  const id = Number(new URLSearchParams(window.location.search).get("id"));
  if (!Number.isInteger(id) || id <= 0) {
    mostraModulo();
    return;
  }
  const { ok, dati } = await chiediAlServer(`/api/analyses/${id}`);
  if (ok) {
    mostraRisultato(dati, false);
  } else {
    mostraModulo();
    mostraErrore("Questo risultato non c'è più: forse è stato eliminato o ha più di 90 giorni.");
  }
}
window.addEventListener("popstate", apriDaIndirizzo);
apriDaIndirizzo();
caricaRecenti();
