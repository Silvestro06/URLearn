// Disegno della spiegazione del verdetto (Tappa 6): parti evidenziate, legenda numerata, fattori dell'IA.
//
// SICUREZZA: tutto il testo viene inserito con textContent o createTextNode. Anche se un link o un
// messaggio contengono codice HTML malevolo, viene mostrato come semplice testo (protezione XSS, RNF-14).
//
// ACCESSIBILITÀ (RNF-09): le parti evidenziate hanno un colore, una sottolineatura con stile diverso
// e un NUMERO che rimanda alla legenda. Così si capiscono anche senza distinguere i colori,
// senza mouse e con un lettore di schermo.
//
// Questo file serve a DUE pagine: index.html (nuova analisi) e analisi.html (analisi riaperta
// dalla cronologia). Le icone dei verdetti (ICONE_VERDETTO) sono in comune.js.

// Tipo di evidenziazione, in base ai motivi: decide colore e stile della sottolineatura
function categoriaEvidenziazione(motivi) {
  if (motivi.includes("link_sospetto")) return "ev-link";
  const altri = motivi.filter((motivo) => motivo !== "frase_sospetta");
  if (altri.length === 0) return "ev-frase";
  if (altri.every((motivo) => motivo.startsWith("modello:"))) return "ev-modello";
  return "ev-regola";
}

// Trasforma i segmenti ricevuti dal server in testo con parti evidenziate + legenda numerata
function disegnaSegmenti(segmenti, classeContenitore) {
  const contenitore = document.createElement("p");
  contenitore.className = `evidenziato ${classeContenitore}`;
  const legenda = document.createElement("ol");
  legenda.className = "legenda";
  const numeri = new Map(); // descrizione -> numero nella legenda
  let precedenti = [];      // descrizioni del pezzo precedente (per non ripetere i numeri)

  for (const segmento of segmenti) {
    if (segmento.motivi.length === 0) {
      contenitore.append(document.createTextNode(segmento.testo));
      precedenti = [];
      continue;
    }
    const evidenziato = document.createElement("mark");
    evidenziato.className = `ev ${categoriaEvidenziazione(segmento.motivi)}`;
    evidenziato.textContent = segmento.testo;

    const numeriNuovi = [];
    for (const [posizione, descrizione] of segmento.descrizioni.entries()) {
      if (!numeri.has(descrizione)) {
        numeri.set(descrizione, numeri.size + 1);
        const voce = document.createElement("li");
        voce.textContent = descrizione;
        // RF-17: quale segnale è, per collegarlo alla sezione Impara. In un pezzo ogni motivo ha una
        // sola descrizione, nello stesso ordine: se i due elenchi sono lunghi uguali, si corrispondono.
        if (segmento.motivi.length === segmento.descrizioni.length) voce.dataset.motivo = segmento.motivi[posizione];
        legenda.append(voce);
      }
      // Il numero si mostra solo dove una spiegazione INIZIA, non su ogni pezzo
      if (!precedenti.includes(descrizione)) numeriNuovi.push(numeri.get(descrizione));
    }
    if (numeriNuovi.length > 0) {
      const numero = document.createElement("sup");
      numero.className = "ev-numero";
      numero.textContent = numeriNuovi.join(",");
      evidenziato.append(numero);
    }
    contenitore.append(evidenziato);
    precedenti = segmento.descrizioni;
  }
  return { contenitore, legenda, vuota: numeri.size === 0 };
}

function creaScheda(titolo, rigaPunteggio, dettaglioPunteggio) {
  const scheda = document.createElement("article");
  scheda.className = "scheda";
  const intestazione = document.createElement("h3");
  intestazione.textContent = titolo;
  const punteggio = document.createElement("p");
  punteggio.className = "punteggio-parziale";
  punteggio.textContent = rigaPunteggio;
  const dettaglio = document.createElement("span");
  dettaglio.className = "punteggio-dettaglio";
  dettaglio.textContent = ` (${dettaglioPunteggio})`;
  punteggio.append(dettaglio);
  scheda.append(intestazione, punteggio);
  return scheda;
}

function aggiungiSegmenti(scheda, segmenti, classe, messaggioSeVuoto) {
  const { contenitore, legenda, vuota } = disegnaSegmenti(segmenti, classe);
  scheda.append(contenitore);
  const sotto = document.createElement("p");
  if (vuota) {
    sotto.className = "nessun-segnale";
    sotto.textContent = messaggioSeVuoto;
    scheda.append(sotto);
  } else {
    sotto.className = "titolo-legenda";
    sotto.textContent = "Perché è evidenziato:";
    scheda.append(sotto, legenda);
  }
}

function aggiungiFattoriModello(scheda, fattori) {
  if (!fattori || fattori.length === 0) return;
  const dettagli = document.createElement("details");
  const sommario = document.createElement("summary");
  sommario.textContent = "Cosa ha guardato l'intelligenza artificiale nel nome del sito";
  const lista = document.createElement("ul");
  lista.className = "fattori";
  for (const fattore of fattori) {
    const aumenta = fattore.effetto === "aumenta il rischio";
    const voce = document.createElement("li");
    voce.className = aumenta ? "fattore-aumenta" : "fattore-riduce";
    voce.textContent = `${aumenta ? "▲" : "▼"} ${fattore.descrizione}: ${fattore.valore} — `
      + `${fattore.effetto} (effetto ${fattore.forza})`;
    voce.dataset.motivo = `modello:${fattore.caratteristica}`; // RF-17
    lista.append(voce);
  }
  dettagli.append(sommario, lista);
  scheda.append(dettagli);
}

function schedaLink(link) {
  const titolo = link.origine === "indirizzo inserito" ? "Il link che hai inserito" : "Link trovato nel messaggio";
  const scheda = creaScheda(
    titolo,
    `Rischio del link: ${link.punteggio}/100`,
    `nome del sito valutato dall'IA: ${link.punteggio_modello} + segnali nell'indirizzo: ${link.punti_regole}, `
      + "massimo 100",
  );
  aggiungiSegmenti(scheda, link.segmenti, "evidenziato-url", "Nessun elemento sospetto trovato nell'indirizzo.");
  aggiungiFattoriModello(scheda, link.fattori_modello);
  return scheda;
}

function schedaTesto(testo) {
  const scheda = creaScheda(
    "Il testo del messaggio",
    `Rischio del testo: ${testo.punteggio}/100`,
    `contenuto valutato dall'IA: ${testo.punteggio_modello} + segnali nel testo: ${testo.punti_regole}, massimo 100`,
  );
  aggiungiSegmenti(scheda, testo.segmenti, "evidenziato-testo", "Nessun elemento sospetto trovato nel testo.");
  return scheda;
}

// Una frase che spiega come i punteggi parziali diventano il punteggio finale
function testoComposizione(spiegazione) {
  const parti = spiegazione.url.length + (spiegazione.testo ? 1 : 0);
  if (parti < 2) return "";
  let frase = "Il punteggio finale è il più alto tra quelli dei link e del testo";
  if (spiegazione.bonus_concordanza) frase += ", più 10 punti perché sia un link sia il testo sono sospetti";
  return frase + ".";
}

// Funzione principale, chiamata da app.js e da analisi.js
function disegnaVerdetto(dati) {
  const badge = document.getElementById("risultato-badge");
  badge.textContent = `${ICONE_VERDETTO[dati.verdetto] ?? ""} ${dati.verdetto}`;
  badge.className = `badge badge-${dati.verdetto.toLowerCase()}`;
  document.getElementById("risultato-punteggio").textContent = dati.punteggio;
  const barra = document.getElementById("risultato-barra");
  barra.style.width = `${dati.punteggio}%`;
  barra.className = `barra-riempimento barra-${dati.verdetto.toLowerCase()}`;

  // Avviso sui dati personali nascosti (RNF-16, RNF-17)
  const privacy = document.getElementById("avviso-privacy");
  privacy.textContent = dati.descrizione_dati_nascosti
    ? `Per proteggere la tua privacy abbiamo nascosto prima dell'analisi: ${dati.descrizione_dati_nascosti}.`
    : "";
  privacy.hidden = !dati.descrizione_dati_nascosti;

  const contenitore = document.getElementById("risultato-spiegazione");
  contenitore.replaceChildren();
  const spiegazione = dati.spiegazione;
  document.getElementById("risultato-composizione").textContent = spiegazione ? testoComposizione(spiegazione) : "";
  if (!spiegazione) return;

  // Ordine: prima il link inserito, poi il testo, poi i link trovati nel testo
  const inserito = spiegazione.url.filter((link) => link.origine === "indirizzo inserito");
  const nelTesto = spiegazione.url.filter((link) => link.origine !== "indirizzo inserito");
  for (const link of inserito) contenitore.append(schedaLink(link));
  if (spiegazione.testo) contenitore.append(schedaTesto(spiegazione.testo));
  for (const link of nelTesto) contenitore.append(schedaLink(link));
  aggiungiCollegamentiImpara(contenitore);
}

// ---------------------------------------------------------------- Collegamenti alla sezione Impara (Tappa 9, RF-17)
// Accanto a ogni segnale spiegato aggiungiamo "Approfondisci", che porta all'unità formativa giusta.
// Quale unità? Lo dice data/impara.json: ogni unità elenca i segnali che spiega.

// Il file si scarica una volta sola, all'apertura della pagina; se non arriva, niente collegamenti
const caricamentoImpara = fetch("data/impara.json")
  .then((risposta) => (risposta.ok ? risposta.json() : null))
  .catch(() => null);

function unitaPerMotivo(impara, motivo) {
  const segnale = motivo.startsWith("modello:") ? motivo.slice("modello:".length) : motivo;
  return impara.unita.find((unita) => unita.segnali.includes(segnale)) ?? null;
}

async function aggiungiCollegamentiImpara(radice) {
  const impara = await caricamentoImpara;
  if (!impara) return;
  for (const voce of radice.querySelectorAll("[data-motivo]")) {
    const unita = unitaPerMotivo(impara, voce.dataset.motivo);
    if (!unita || voce.querySelector(".link-impara")) continue;
    const collegamento = document.createElement("a");
    collegamento.className = "link-impara";
    collegamento.href = `impara.html#${unita.id}`;
    collegamento.textContent = "Approfondisci";
    // Per i lettori di schermo: "Approfondisci" da solo non dice COSA si approfondisce
    collegamento.setAttribute("aria-label", `Approfondisci: ${unita.titolo}`);
    voce.append(" ", collegamento);
  }
}


// ---------------------------------------------------------------- Spiegazione dell'assistente (Tappa 7)

function mostraAssistenteInAttesa() {
  const testo = document.getElementById("assistente-testo");
  testo.textContent = "L'assistente sta scrivendo la spiegazione";
  testo.className = "assistente-attesa";
  document.getElementById("assistente-consiglio").hidden = true;
  document.getElementById("assistente-fonte").textContent = "";
}

function mostraAssistente(spiegazione) {
  const testo = document.getElementById("assistente-testo");
  testo.textContent = spiegazione.frasi.join(" ");
  testo.className = "";

  const consiglio = document.getElementById("assistente-consiglio");
  consiglio.replaceChildren();
  if (spiegazione.consiglio) {
    const etichetta = document.createElement("strong");
    etichetta.textContent = "Consiglio: ";
    consiglio.append(etichetta, document.createTextNode(spiegazione.consiglio));
  }
  consiglio.hidden = !spiegazione.consiglio;

  let fonte;
  if (spiegazione.fonte === "assistente IA") {
    fonte = "Scritta dall'assistente IA usando solo i segnali trovati dall'analisi.";
    if (spiegazione.frasi_scartate > 0) {
      fonte += ` ${spiegazione.frasi_scartate === 1 ? "Una frase non verificabile è stata scartata"
        : `${spiegazione.frasi_scartate} frasi non verificabili sono state scartate`}.`;
    }
  } else {
    fonte = "Spiegazione automatica: in questo momento l'assistente IA non è disponibile.";
  }
  document.getElementById("assistente-fonte").textContent = fonte;
}

function mostraAssistenteNonArrivato() {
  const testo = document.getElementById("assistente-testo");
  testo.textContent = "La spiegazione sta richiedendo più tempo del previsto. "
    + "Il verdetto e le parti evidenziate qui sotto sono comunque già completi.";
  testo.className = "";
}

// Per le analisi riaperte dalla cronologia che non hanno la spiegazione in parole semplici:
// fatte prima della Tappa 7, oppure interrotte perché il server si era spento.
function mostraAssistenteNonDisponibile() {
  const testo = document.getElementById("assistente-testo");
  testo.textContent = "Per questa analisi la spiegazione in parole semplici non è disponibile. "
    + "Il verdetto e le parti evidenziate qui sotto sono comunque completi.";
  testo.className = "";
  document.getElementById("assistente-consiglio").hidden = true;
  document.getElementById("assistente-fonte").textContent = "";
}

// ---------------------------------------------------------------- Attesa della spiegazione (Tappe 7-8)
// La spiegazione dell'assistente si prepara DOPO il verdetto: la chiediamo al server ogni secondo
// finché non è pronta (RNF-02). Per un'analisi riaperta dalla cronologia di solito è già pronta,
// e arriva alla prima richiesta.

const PAUSA_MS = 1000;
const TENTATIVI_MASSIMI = 20;
let analisiInAttesa = null; // l'analisi di cui stiamo aspettando la spiegazione

const aspetta = (millisecondi) => new Promise((fatto) => setTimeout(fatto, millisecondi));

async function attendiSpiegazione(idAnalisi) {
  analisiInAttesa = idAnalisi;
  mostraAssistenteInAttesa();
  for (let tentativo = 0; tentativo < TENTATIVI_MASSIMI; tentativo++) {
    if (tentativo > 0) await aspetta(PAUSA_MS);  // la prima volta chiediamo subito
    if (analisiInAttesa !== idAnalisi) return;   // nel frattempo è partita un'altra analisi
    const { ok, stato, dati } = await chiediAlServer(`/api/analyses/${idAnalisi}/spiegazione`);
    if (analisiInAttesa !== idAnalisi) return;
    if (stato === 404) {                          // l'analisi è stata eliminata nel frattempo
      mostraAssistenteNonDisponibile();
      return;
    }
    if (!ok) continue;                            // problema momentaneo: riproviamo al giro dopo
    if (dati.stato === "pronta") {
      mostraAssistente(dati);
      return;
    }
    if (dati.stato === "non_richiesta" || dati.stato === "interrotta") {
      mostraAssistenteNonDisponibile();
      return;
    }
  }
  if (analisiInAttesa === idAnalisi) mostraAssistenteNonArrivato();
}
