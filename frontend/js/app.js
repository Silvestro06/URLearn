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
  document.getElementById("risultato-avviso").textContent = dati.avviso;
  boxErrore.hidden = true;
  boxRisultato.hidden = false;
}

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