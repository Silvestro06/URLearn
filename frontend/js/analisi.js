// Pagina di dettaglio (analisi.html?id=12): riapre un'analisi della cronologia (RF-13).
// Usa le funzioni di comune.js e spiegazione.js: il risultato si disegna con LO STESSO codice
// della pagina principale, quindi si vede esattamente come il giorno in cui è stato fatto.

const boxErrore = document.getElementById("messaggio-errore");
const boxRisultato = document.getElementById("risultato");
const pulsanteElimina = document.getElementById("pulsante-elimina");

// Il numero dell'analisi è nell'indirizzo della pagina: analisi.html?id=12
const idAnalisi = Number(new URLSearchParams(window.location.search).get("id"));

function mostraErrore(testo) {
  boxErrore.textContent = testo;
  boxErrore.hidden = false;
  boxRisultato.hidden = true;
  pulsanteElimina.hidden = true;
}

// Le analisi fatte con le prime versioni di URLearn non hanno le parti evidenziate:
// in quel caso mostriamo almeno il link e il testo così come erano stati salvati.
function mostraContenutoSemplice(dati) {
  const box = document.getElementById("contenuto-semplice");
  box.hidden = Boolean(dati.spiegazione);
  if (dati.spiegazione) return;
  document.getElementById("contenuto-url").textContent = dati.url ?? "(nessun link)";
  document.getElementById("contenuto-testo").textContent = dati.testo ?? "(nessun testo)";
}

async function caricaDettaglio() {
  if (!Number.isInteger(idAnalisi) || idAnalisi <= 0) {
    mostraErrore("Indirizzo della pagina non valido: manca il numero dell'analisi.");
    return;
  }
  const { ok, stato, dati } = await chiediAlServer(`/api/analyses/${idAnalisi}`);
  if (!ok) {
    mostraErrore(stato === 404
      ? "Analisi non trovata: forse è stata eliminata, è più vecchia di 90 giorni "
        + "oppure è stata fatta da un altro browser."
      : dati.errore);
    return;
  }
  document.getElementById("data-analisi").textContent = `Analisi del ${formattaData(dati.creata_il)}`;
  document.title = `Analisi del ${formattaData(dati.creata_il)} – URLearn`;
  disegnaVerdetto(dati);      // in spiegazione.js
  mostraContenutoSemplice(dati);
  boxErrore.hidden = true;
  boxRisultato.hidden = false;
  pulsanteElimina.hidden = false;
  attendiSpiegazione(dati.id); // in spiegazione.js: di solito è già pronta e arriva subito
}

pulsanteElimina.addEventListener("click", async () => {
  if (!confirm("Vuoi eliminare questa analisi? L'operazione non si può annullare.")) return;
  const { ok, stato, dati } = await chiediAlServer(`/api/analyses/${idAnalisi}`, { method: "DELETE" });
  if (!ok && stato !== 404) { // 404 = era già stata eliminata: va bene lo stesso
    boxErrore.textContent = dati.errore; // qui NON nascondiamo il risultato: l'analisi c'è ancora
    boxErrore.hidden = false;
    return;
  }
  // Torniamo alla cronologia, che mostrerà il messaggio "Analisi eliminata."
  window.location.href = "cronologia.html?eliminata=1";
});

caricaDettaglio();
