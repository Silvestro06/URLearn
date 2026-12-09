// Funzioni usate da PIÙ pagine (Tappa 8): date, richieste al server, voci della cronologia.
// Si carica per primo in ogni pagina, prima degli altri file JavaScript.
//
// SICUREZZA: anche qui i testi arrivati dal server si inseriscono SOLO con textContent,
// mai come HTML: un link o un messaggio con codice nascosto restano semplice testo (RNF-14).

const ICONE_VERDETTO = { Sicuro: "✔", Sospetto: "⚠", Pericoloso: "✖" };

// Data e ora nel formato italiano, es. "09/12/2026, 18:27".
// Il server salva le date nel fuso UTC; il browser le converte nell'ora del tuo computer.
function formattaData(testoData) {
  return new Date(testoData).toLocaleString("it-IT", {
    day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

// Manda una richiesta al server e restituisce { ok, stato, dati }.
// Non "esplode" mai: se il server non risponde, ok è false e dati.errore spiega il problema in italiano.
async function chiediAlServer(indirizzo, opzioni = {}) {
  let risposta;
  try {
    risposta = await fetch(indirizzo, opzioni);
  } catch (errore) {
    return {
      ok: false,
      stato: 0,
      dati: { errore: "Impossibile contattare il server. Controlla che sia acceso e riprova." },
    };
  }
  let dati = {};
  if (risposta.status !== 204) { // 204 = "fatto, nessun contenuto": non c'è niente da leggere
    try {
      dati = await risposta.json();
    } catch (errore) {
      dati = {}; // la risposta non era in formato JSON (es. un errore imprevisto del server)
    }
  }
  if (!risposta.ok && !dati.errore) dati.errore = "Si è verificato un errore. Riprova.";
  return { ok: risposta.ok, stato: risposta.status, dati };
}

// Cosa mostrare di un'analisi negli elenchi: il link, oppure l'inizio del testo
function anteprima(voce) {
  if (voce.url) return voce.url;
  const testo = (voce.testo ?? "").replace(/\s+/g, " "); // gli "a capo" diventano spazi
  return testo.length > 90 ? `${testo.slice(0, 90)}…` : testo;
}

// Una voce della cronologia: data, verdetto e contenuto, che è anche il collegamento al dettaglio (RF-13).
// Se si passa la funzione "quandoElimini", aggiunge anche il pulsante "Elimina" (RF-15).
function creaVoceCronologia(voce, quandoElimini) {
  const riga = document.createElement("li");
  riga.className = "voce";

  const data = document.createElement("span");
  data.className = "voce-data";
  data.textContent = formattaData(voce.creata_il);

  const verdetto = document.createElement("span");
  verdetto.className = `badge badge-piccolo badge-${voce.verdetto.toLowerCase()}`;
  verdetto.textContent = `${ICONE_VERDETTO[voce.verdetto] ?? ""} ${voce.verdetto} · ${voce.punteggio}/100`;

  const collegamento = document.createElement("a");
  collegamento.className = "voce-contenuto";
  collegamento.href = `analisi.html?id=${encodeURIComponent(voce.id)}`;
  collegamento.textContent = anteprima(voce);

  riga.append(data, verdetto, collegamento);

  if (quandoElimini) {
    const pulsante = document.createElement("button");
    pulsante.type = "button";
    pulsante.className = "pulsante-piccolo pulsante-secondario";
    pulsante.textContent = "Elimina";
    // Per chi usa un lettore di schermo "Elimina" da solo non dice QUALE analisi: lo aggiungiamo
    pulsante.setAttribute("aria-label", `Elimina l'analisi del ${formattaData(voce.creata_il)}`);
    pulsante.addEventListener("click", () => quandoElimini(voce));
    riga.append(pulsante);
  }
  return riga;
}
