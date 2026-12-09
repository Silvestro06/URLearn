// Pagina principale (index.html): il modulo per analizzare e le ultime analisi.
// Usa le funzioni di comune.js e spiegazione.js, caricati prima di questo file.

// 1. Troviamo nella pagina gli elementi che ci servono
const modulo = document.getElementById("modulo-analisi");
const campoUrl = document.getElementById("campo-url");
const campoTesto = document.getElementById("campo-testo");
const pulsante = document.getElementById("pulsante-analizza");
const pulsanteRianalizza = document.getElementById("pulsante-rianalizza");
const boxErrore = document.getElementById("messaggio-errore");
const boxRisultato = document.getElementById("risultato");

let ultimaRichiesta = null; // cosa abbiamo chiesto l'ultima volta (serve per "Analizza di nuovo")

// 2. Funzioni di aiuto per mostrare errore e risultato
function mostraErrore(testo) {
  boxErrore.textContent = testo;
  boxErrore.hidden = false;
  boxRisultato.hidden = true;
}

// RF-14: se il risultato viene dalla cronologia, lo diciamo, e offriamo di rifare l'analisi
function mostraAvvisoCronologia(dati) {
  const avviso = document.getElementById("avviso-cronologia");
  avviso.hidden = !dati.da_cronologia;
  if (dati.da_cronologia) {
    document.getElementById("avviso-cronologia-testo").textContent =
      `Avevi già analizzato questo contenuto il ${formattaData(dati.creata_il)}: `
      + "ecco il risultato salvato, senza ripetere l'analisi.";
  }
}

function mostraRisultato(dati) {
  disegnaVerdetto(dati); // in spiegazione.js: badge, barra, schede con le parti evidenziate
  document.getElementById("risultato-avviso").textContent = dati.avviso ?? "";
  mostraAvvisoCronologia(dati);
  boxErrore.hidden = true;
  boxRisultato.hidden = false;
  attendiSpiegazione(dati.id); // in spiegazione.js: la spiegazione dell'assistente arriva qualche secondo dopo
}

// 3. Le ultime 5 analisi, sotto il modulo (l'elenco completo è nella pagina Cronologia)
const listaCronologia = document.getElementById("lista-cronologia");
const cronologiaVuota = document.getElementById("cronologia-vuota");
const linkCronologia = document.getElementById("link-cronologia");

async function caricaUltimeAnalisi() {
  const { ok, dati } = await chiediAlServer("/api/history?per_pagina=5");
  if (!ok) return; // se la cronologia non si carica, la pagina continua a funzionare lo stesso

  listaCronologia.replaceChildren(); // svuota l'elenco prima di riempirlo
  for (const voce of dati.voci) listaCronologia.append(creaVoceCronologia(voce));
  cronologiaVuota.hidden = dati.totale > 0;
  linkCronologia.hidden = dati.totale === 0;
  linkCronologia.querySelector("a").textContent = `Vedi tutta la cronologia (${dati.totale} analisi)`;
}

caricaUltimeAnalisi(); // la carichiamo subito, all'apertura della pagina

// 4. Invio della richiesta al server
async function inviaAnalisi(corpo) {
  pulsante.disabled = true;
  pulsanteRianalizza.disabled = true;
  pulsante.textContent = "Analisi in corso…";

  const { ok, dati } = await chiediAlServer("/api/analyses", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(corpo),
  });
  if (ok) {
    mostraRisultato(dati);
    caricaUltimeAnalisi(); // aggiorna l'elenco con la nuova analisi
  } else {
    mostraErrore(dati.errore);
  }

  pulsante.disabled = false;
  pulsanteRianalizza.disabled = false;
  pulsante.textContent = "Analizza";
  return ok;
}

// 5. Cosa succede quando l'utente preme "Analizza"
modulo.addEventListener("submit", async (evento) => {
  evento.preventDefault(); // impedisce al browser di ricaricare la pagina

  const url = campoUrl.value.trim();
  const testo = campoTesto.value.trim();

  // Primo controllo veloce nel browser (il controllo vero lo fa il server)
  if (url === "" && testo === "") {
    mostraErrore("Inserisci un indirizzo web, un testo, oppure entrambi.");
    return;
  }

  ultimaRichiesta = { url: url || null, testo: testo || null };
  await inviaAnalisi(ultimaRichiesta);
});

// 6. "Analizza di nuovo" (RF-14): stessa richiesta, ma chiediamo al server di rifare l'analisi
pulsanteRianalizza.addEventListener("click", async () => {
  if (ultimaRichiesta === null) return;
  const riuscita = await inviaAnalisi({ ...ultimaRichiesta, forza_nuova: true });
  // il pulsante sparisce insieme all'avviso: spostiamo l'attenzione sul nuovo risultato
  if (riuscita) document.getElementById("titolo-risultato").focus();
});
