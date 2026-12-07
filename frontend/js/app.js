// 1. Troviamo nella pagina gli elementi che ci servono
const modulo = document.getElementById("modulo-analisi");
const campoUrl = document.getElementById("campo-url");
const campoTesto = document.getElementById("campo-testo");
const pulsante = document.getElementById("pulsante-analizza");
const boxErrore = document.getElementById("messaggio-errore");
const boxRisultato = document.getElementById("risultato");

// 2. Funzioni di aiuto per mostrare/nascondere errore e risultato
function mostraErrore(testo) {
  boxErrore.textContent = testo;
  boxErrore.hidden = false;
  boxRisultato.hidden = true;
}

function mostraRisultato(dati) {
  document.getElementById("risultato-verdetto").textContent = dati.verdetto;
  document.getElementById("risultato-punteggio").textContent = dati.punteggio;
  document.getElementById("risultato-avviso").textContent = dati.avviso ?? "";

  // Elenco dei segnali di allarme (es. "Il link è accorciato...")
  const listaSegnali = document.getElementById("risultato-segnali");
  listaSegnali.replaceChildren();
  for (const segnale of dati.segnali ?? []) {
    const voce = document.createElement("li");
    let testoVoce = segnale.descrizione;
    if (segnale.parole && segnale.parole.length > 0) {
      testoVoce += ` (parole: ${segnale.parole.join(", ")})`;
    }
    if (segnale.origine && segnale.origine.startsWith("link nel testo")) {
      testoVoce += ` [${segnale.origine}]`;
    }
    voce.textContent = testoVoce;
    listaSegnali.append(voce);
  }

  // Punteggi parziali, quando l'analisi ha riguardato sia link sia testo
  const parziali = document.getElementById("risultato-parziali");
  const pezzi = [];
  if (dati.punteggio_url !== null && dati.punteggio_url !== undefined) pezzi.push(`link: ${dati.punteggio_url}/100`);
  if (dati.punteggio_testo !== null && dati.punteggio_testo !== undefined) pezzi.push(`testo: ${dati.punteggio_testo}/100`);
  parziali.textContent = pezzi.length > 1 ? `Dettaglio: ${pezzi.join(" · ")}` : "";
  parziali.hidden = pezzi.length < 2;
  document.getElementById("titolo-segnali").hidden = listaSegnali.children.length === 0;
  boxErrore.hidden = true;
  boxRisultato.hidden = false;
}

// 2b. Cronologia: chiede al server le ultime analisi e le mostra in un elenco
const listaCronologia = document.getElementById("lista-cronologia");
const cronologiaVuota = document.getElementById("cronologia-vuota");

function formattaData(testoData) {
  return new Date(testoData).toLocaleString("it-IT", {
    day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

async function caricaCronologia() {
  try {
    const risposta = await fetch("/api/history");
    if (!risposta.ok) return;
    const voci = await risposta.json();

    listaCronologia.replaceChildren(); // svuota l'elenco prima di riempirlo
    cronologiaVuota.hidden = voci.length > 0;

    for (const voce of voci) {
      const riga = document.createElement("li");

      const data = document.createElement("span");
      data.className = "voce-data";
      data.textContent = formattaData(voce.creata_il);

      const verdetto = document.createElement("span");
      verdetto.className = "voce-verdetto";
      verdetto.textContent = `${voce.verdetto} (${voce.punteggio}/100)`;

      const contenuto = document.createElement("span");
      contenuto.className = "voce-contenuto";
      contenuto.textContent = voce.url ?? voce.testo.slice(0, 80) + "…";

      riga.append(data, verdetto, contenuto);
      listaCronologia.append(riga);
    }
  } catch (errore) {
    // Se la cronologia non si carica, la pagina continua a funzionare lo stesso
  }
}

caricaCronologia(); // la carichiamo subito, all'apertura della pagina

// 3. Cosa succede quando l'utente preme "Analizza"
modulo.addEventListener("submit", async (evento) => {
  evento.preventDefault(); // impedisce al browser di ricaricare la pagina

  const url = campoUrl.value.trim();
  const testo = campoTesto.value.trim();

  // Primo controllo veloce nel browser (il controllo vero lo fa il server)
  if (url === "" && testo === "") {
    mostraErrore("Inserisci un indirizzo web, un testo, oppure entrambi.");
    return;
  }

  pulsante.disabled = true;
  pulsante.textContent = "Analisi in corso…";

  try {
    const risposta = await fetch("/api/analyses", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: url || null, testo: testo || null }),
    });
    const dati = await risposta.json();

    if (risposta.ok) {
      mostraRisultato(dati);
      caricaCronologia(); // aggiorna l'elenco con la nuova analisi
    } else {
      mostraErrore(dati.errore || "Si è verificato un errore. Riprova.");
    }
  } catch (errore) {
    mostraErrore("Impossibile contattare il server. Controlla che sia acceso e riprova.");
  } finally {
    pulsante.disabled = false;
    pulsante.textContent = "Analizza";
  }
});
