// Funzioni usate da PIÙ pagine: creare elementi, icone, date, richieste al server, finestra di conferma.
// Si carica per primo in ogni pagina, prima degli altri file JavaScript.
//
// SICUREZZA: i testi arrivati dal server o scritti dall'utente si inseriscono SOLO come testo
// (append con una stringa, oppure textContent), mai come HTML: un link o un messaggio con del
// codice nascosto resta semplice testo (RNF-14).

// Il file con le lezioni di Impara. "?v=2", qui e nelle pagine HTML, fa sì che un browser che aveva aperto
// URLearn con la vecchia grafica non riusi i file che si era salvato. Non serve cambiarlo a ogni modifica:
// ora il server chiede al browser di controllare sempre se un file è cambiato (backend/sicurezza.py).
const LEZIONI = "data/impara.json?v=2";

// ---------------------------------------------------------------- Creare elementi della pagina

// crea("p", "nota", "Ciao") -> <p class="nota">Ciao</p>
// Il contenuto può essere testo, un altro elemento o più cose insieme; ciò che è null viene saltato.
function crea(tag, classe = "", ...contenuto) {
  const nuovo = document.createElement(tag);
  if (classe) nuovo.className = classe;
  nuovo.append(...contenuto.filter((pezzo) => pezzo !== null && pezzo !== undefined && pezzo !== ""));
  return nuovo;
}

// Un'icona presa dal file img/icone.svg. È decorativa: il significato è sempre scritto anche a parole.
function icona(nome, classe = "") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", `icona ${classe}`.trim());
  svg.setAttribute("aria-hidden", "true");
  const disegno = document.createElementNS("http://www.w3.org/2000/svg", "use");
  disegno.setAttribute("href", `img/icone.svg#${nome}`);
  svg.append(disegno);
  return svg;
}

function creaBottone(classe, nomeIcona, testo, quandoPremuto) {
  const bottone = crea("button", `bottone ${classe}`.trim(), nomeIcona ? icona(nomeIcona) : null, testo);
  bottone.type = "button";
  if (quandoPremuto) bottone.addEventListener("click", quandoPremuto);
  return bottone;
}

function creaCollegamento(classe, indirizzo, ...contenuto) {
  const collegamento = crea("a", classe, ...contenuto);
  collegamento.href = indirizzo;
  return collegamento;
}

// Un'immagine: se il testo alternativo è vuoto, i lettori di schermo la saltano (è solo decorativa)
function creaImmagine(file, alternativa = "", classe = "") {
  const immagine = crea("img", classe);
  immagine.src = file;
  immagine.alt = alternativa;
  immagine.decoding = "async";
  return immagine;
}

// ---------------------------------------------------------------- Verdetti

// Ogni verdetto ha un'icona diversa, non solo un colore (RNF-09)
const ICONE_VERDETTO = { Sicuro: "spunta", Sospetto: "attenzione", Pericoloso: "stop" };

function creaEtichettaVerdetto(verdetto) {
  return crea("span", `etichetta-verdetto verdetto-${verdetto.toLowerCase()}`,
    icona(ICONE_VERDETTO[verdetto] ?? "occhio"), verdetto);
}

// ---------------------------------------------------------------- Date

const ORA = { hour: "2-digit", minute: "2-digit" };

// Data e ora nel formato italiano, es. "23/12/2026, 16:04".
// Il server salva le date nel fuso UTC; il browser le converte nell'ora del tuo computer.
function formattaData(testoData) {
  return new Date(testoData).toLocaleString("it-IT", { day: "2-digit", month: "2-digit", year: "numeric", ...ORA });
}

// Il giorno come lo diremmo a voce: "Oggi", "Ieri" oppure "12 dicembre 2026"
function nomeDelGiorno(testoData) {
  const data = new Date(testoData);
  const mezzanotte = (giorno) => new Date(giorno.getFullYear(), giorno.getMonth(), giorno.getDate());
  const giorniFa = Math.round((mezzanotte(new Date()) - mezzanotte(data)) / 86400000); // millisecondi in un giorno
  if (giorniFa === 0) return "Oggi";
  if (giorniFa === 1) return "Ieri";
  return data.toLocaleDateString("it-IT", { day: "numeric", month: "long", year: "numeric" });
}

function soloOra(testoData) {
  return new Date(testoData).toLocaleTimeString("it-IT", ORA);
}

// ---------------------------------------------------------------- Richieste al server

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

// ---------------------------------------------------------------- Voci della cronologia

// Cosa mostrare di un'analisi negli elenchi: l'inizio del messaggio, oppure il link
function anteprima(voce) {
  if (!voce.testo) return voce.url ?? "";
  const testo = voce.testo.replace(/\s+/g, " "); // gli "a capo" diventano spazi
  return testo.length > 110 ? `${testo.slice(0, 110)}…` : testo;
}

// Una voce: verdetto, inizio del contenuto e ora. Tutta la voce è un collegamento al risultato (RF-13).
function creaVoce(voce, conGiorno = false) {
  const quando = conGiorno ? `${nomeDelGiorno(voce.creata_il)}, ${soloOra(voce.creata_il)}` : soloOra(voce.creata_il);
  return creaCollegamento(
    `voce voce-${voce.verdetto.toLowerCase()}`, `cronologia.html?id=${encodeURIComponent(voce.id)}`,
    crea("span", "voce-riga", creaEtichettaVerdetto(voce.verdetto), crea("span", "voce-quando", quando)),
    crea("span", voce.testo ? "voce-contenuto" : "voce-contenuto indirizzo", anteprima(voce)),
  );
}

// ---------------------------------------------------------------- Finestra di conferma

// Mostra una finestra con due pulsanti e restituisce true se la persona conferma.
// Usa <dialog>: il browser tiene l'attenzione dentro la finestra e la chiude con il tasto Esc.
function chiediConferma(titolo, spiegazione, testoConferma) {
  return new Promise((rispondi) => {
    const finestra = crea("dialog", "conferma");
    const titoloFinestra = crea("h2", "", titolo);
    titoloFinestra.id = "titolo-conferma";
    finestra.setAttribute("aria-labelledby", titoloFinestra.id);

    const chiudi = (risposta) => { finestra.close(); finestra.remove(); rispondi(risposta); };
    const annulla = creaBottone("bottone-chiaro", null, "Annulla", () => chiudi(false));
    const conferma = creaBottone("bottone-pericolo", "cestino", testoConferma, () => chiudi(true));
    finestra.addEventListener("cancel", (evento) => { evento.preventDefault(); chiudi(false); }); // tasto Esc
    finestra.append(titoloFinestra, crea("p", "", spiegazione), crea("div", "azioni", annulla, conferma));
    document.body.append(finestra);
    finestra.showModal();
    annulla.focus(); // la scelta che non cancella niente è quella già pronta
  });
}
