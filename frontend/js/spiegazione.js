// Il disegno del risultato, uguale nella pagina Analizza e nella Cronologia. Quattro sezioni ben separate:
//   1. il verdetto e la spiegazione in parole semplici;
//   2. che cosa fare adesso (RF-10) e che cosa imparare (RF-17);
//   3. perché: il contenuto con le parti evidenziate e, accanto, una scheda per ogni parte (RF-06, RF-08);
//   4. come si arriva al punteggio.
//
// Ogni parte evidenziata ha un COLORE e un NUMERO, e la sua scheda ha lo stesso colore e lo stesso
// numero: così si capisce anche senza distinguere i colori o con un lettore di schermo (RNF-09).
//
// SICUREZZA: tutto entra nella pagina come testo (vedi crea in comune.js), mai come HTML (RNF-14).

const COLORI_DISPONIBILI = 8; // le classi tinta-1 ... tinta-8 in css/analisi.css

// ---------------------------------------------------------------- 1. Verdetto

const FRASI_VERDETTO = {
  Sicuro: "Non abbiamo trovato segnali forti di truffa.",
  Sospetto: "Ci sono segnali che meritano un controllo in più.",
  Pericoloso: "Ha le caratteristiche tipiche di una truffa.",
};

// La scala da 0 a 100 divisa nelle tre zone, con un segno sul punteggio ottenuto
function creaScala(punteggio, verdetto) {
  const segno = crea("span", "scala-segno");
  segno.style.left = `${punteggio}%`;
  const barra = crea("div", "scala-barra",
    crea("span", "zona zona-sicuro"), crea("span", "zona zona-sospetto"), crea("span", "zona zona-pericoloso"), segno);
  const nomi = crea("div", "scala-nomi", crea("span", "", "Sicuro"), crea("span", "", "Sospetto"), crea("span", "", "Pericoloso"));
  const scala = crea("div", "scala", barra, nomi);
  scala.setAttribute("role", "img");
  scala.setAttribute("aria-label", `${punteggio} su 100, nella zona ${verdetto}. `
    + "Da 0 a 39 è Sicuro, da 40 a 69 è Sospetto, da 70 a 100 è Pericoloso.");
  return scala;
}

function pannelloVerdetto(dati, titolo) {
  const testo = crea(titolo, "titolone", dati.verdetto);
  testo.id = "titolo-risultato";
  testo.tabIndex = -1; // può ricevere l'attenzione quando il risultato compare
  const stima = crea("p", "verdetto-stima", "È una stima e può sbagliare. "); // RNF-20
  stima.append(creaCollegamento("", "area.html?area=ia#ia_limiti", "Perché anche l'IA sbaglia"));
  return crea("section", `pannello verdetto-pannello verdetto-${dati.verdetto.toLowerCase()}`,
    crea("div", "verdetto-testa", icona(ICONE_VERDETTO[dati.verdetto] ?? "occhio", "verdetto-icona"), testo),
    crea("p", "verdetto-frase", FRASI_VERDETTO[dati.verdetto] ?? ""),
    crea("p", "verdetto-punteggio", "Rischio ", crea("strong", "", String(dati.punteggio)), " su 100"),
    creaScala(dati.punteggio, dati.verdetto), stima);
}

// ---------------------------------------------------------------- La spiegazione in parole semplici (Tappa 7)

function pannelloAssistente(titolo) {
  const pannello = crea("section", "pannello assistente",
    crea(titolo, "titolo-sezione", "In parole semplici"), crea("p", "assistente-testo"), crea("p", "assistente-consiglio"),
    crea("p", "assistente-fonte"));
  pannello.setAttribute("aria-live", "polite"); // quando il testo arriva, i lettori di schermo lo leggono
  scriviAssistente(pannello, "L'assistente sta scrivendo la spiegazione", { inAttesa: true });
  return pannello;
}

function scriviAssistente(pannello, testo, { inAttesa = false, consiglio = "", fonte = "" } = {}) {
  const paragrafo = pannello.querySelector(".assistente-testo");
  paragrafo.textContent = testo;
  paragrafo.classList.toggle("in-attesa", inAttesa);
  const rigaConsiglio = pannello.querySelector(".assistente-consiglio");
  rigaConsiglio.replaceChildren();
  if (consiglio) rigaConsiglio.append(icona("mano"), crea("span", "", consiglio));
  rigaConsiglio.hidden = !consiglio;
  const rigaFonte = pannello.querySelector(".assistente-fonte");
  rigaFonte.replaceChildren();
  if (fonte) rigaFonte.append(icona("robot"), crea("span", "", fonte));
  rigaFonte.hidden = !fonte;
}

function mostraAssistente(pannello, spiegazione) {
  // Chi legge deve sapere che il testo l'ha scritto un'intelligenza artificiale (RNF-20 e AI Act, art. 50)
  let fonte = "Spiegazione automatica: in questo momento l'assistente non è disponibile.";
  if (spiegazione.fonte === "assistente IA") {
    fonte = "Testo scritto da un'intelligenza artificiale, solo sui segnali trovati dall'analisi.";
    if (spiegazione.frasi_scartate === 1) fonte += " Una frase non verificabile è stata scartata.";
    if (spiegazione.frasi_scartate > 1) fonte += ` ${spiegazione.frasi_scartate} frasi non verificabili sono state scartate.`;
  }
  scriviAssistente(pannello, spiegazione.frasi.join(" "), { consiglio: spiegazione.consiglio ?? "", fonte });
}

// La spiegazione si prepara DOPO il verdetto: la chiediamo al server ogni secondo finché non è pronta
// (RNF-02). Per un'analisi riaperta dalla cronologia di solito è già pronta e arriva subito.
const PAUSA_MS = 1000;
const TENTATIVI_MASSIMI = 20;
const aspetta = (millisecondi) => new Promise((fatto) => { setTimeout(fatto, millisecondi); });

async function attendiSpiegazione(idAnalisi, pannello) {
  const nonDisponibile = "Per questa analisi la spiegazione in parole semplici non è disponibile. "
    + "Il verdetto e le spiegazioni qui sotto sono comunque completi.";
  for (let tentativo = 0; tentativo < TENTATIVI_MASSIMI; tentativo++) {
    if (tentativo > 0) await aspetta(PAUSA_MS);
    if (!pannello.isConnected) return;           // nel frattempo è stato aperto un altro risultato
    const { ok, stato, dati } = await chiediAlServer(`/api/analyses/${idAnalisi}/spiegazione`);
    if (stato === 404 || dati.stato === "non_richiesta" || dati.stato === "interrotta") {
      scriviAssistente(pannello, nonDisponibile);
      return;
    }
    if (ok && dati.stato === "pronta") {
      mostraAssistente(pannello, dati);
      return;
    }                                            // altrimenti non è ancora pronta: riproviamo al giro dopo
  }
  scriviAssistente(pannello, "La spiegazione sta richiedendo più tempo del previsto. "
    + "Il verdetto e le spiegazioni qui sotto sono comunque già completi.");
}

// ---------------------------------------------------------------- 2a. Che cosa fare adesso (RF-10)

const SITO_POLIZIA_POSTALE = "https://www.commissariatodips.it/";
const AZIONI = {
  Pericoloso: [
    ["Non cliccare e non rispondere", "Non aprire link o allegati e non chiamare i numeri scritti nel messaggio."],
    ["Controlla per un'altra strada", "Apri tu l'app o il sito ufficiale, oppure chiama un numero che conosci già."],
    ["Hai già dato dati o codici?", "Chiama subito la tua banca al numero ufficiale e cambia la password."],
    ["Segnala e cancella", "Puoi segnalarlo alla Polizia Postale, poi cancella il messaggio.", SITO_POLIZIA_POSTALE],
  ],
  Sospetto: [
    ["Aspetta prima di cliccare", "Se il messaggio ti mette fretta, è un motivo in più per fermarti."],
    ["Verifica chi ti scrive", "Usa l'app, il sito ufficiale o un numero che conosci già, non quelli del messaggio."],
    ["Non dare password, codici o dati della carta", "Nessuna azienda seria li chiede con un messaggio."],
    ["Chiedi un parere", "Parlane con una persona di cui ti fidi: chi è fuori dalla situazione vede meglio."],
  ],
  Sicuro: [
    ["Puoi stare più tranquillo", "Ma se non aspettavi questo messaggio, chiediti comunque perché ti è arrivato."],
    ["Attenzione alle richieste", "Se ti chiede dati, codici o soldi, verifica con i canali ufficiali."],
    ["Nel dubbio, fatti da solo la strada", "Scrivi tu l'indirizzo del sito invece di usare il link."],
  ],
};

function pannelloAzioni(dati, titolo) {
  const elenco = crea("ol", "azioni-elenco");
  for (const [azione, spiegazione, sito] of AZIONI[dati.verdetto] ?? AZIONI.Sospetto) {
    const riga = crea("p", "", spiegazione);
    if (sito) {
      const collegamento = creaCollegamento("", sito, "Vai al sito della Polizia Postale");
      collegamento.rel = "noopener noreferrer";
      riga.append(" ", collegamento, ".");
    }
    elenco.append(crea("li", "", crea("strong", "", azione), riga));
  }
  return crea("section", "pannello azioni-pannello", crea(titolo, "titolo-sezione", "Che cosa fare adesso"), elenco);
}

// ---------------------------------------------------------------- 2b. Che cosa imparare (RF-17)
// Quale lezione spiega ogni segnale? Lo dice data/impara.json. Il file si scarica una volta sola.

const caricamentoImpara = fetch(LEZIONI)
  .then((risposta) => (risposta.ok ? risposta.json() : null))
  .catch(() => null);

function lezionePerMotivo(impara, motivo) {
  const segnale = motivo.startsWith("modello:") ? motivo.slice("modello:".length) : motivo;
  return impara.unita.find((unita) => unita.segnali.includes(segnale)) ?? null;
}

function indirizzoLezione(lezione, idAnalisi) {
  // "da" serve alla pagina della lezione per offrire il ritorno a questo risultato
  const pagina = window.location.pathname.includes("cronologia") ? "cronologia" : "analizza";
  return `area.html?area=${lezione.categoria}&da=${pagina}-${idAnalisi}#${lezione.id}`;
}

// Le lezioni più utili per questa analisi: prima quelle legate ai segnali che pesano di più
function lezioniConsigliate(impara, dati) {
  const peso = new Map();
  for (const segnale of dati.segnali ?? []) {
    const lezione = lezionePerMotivo(impara, segnale.id);
    if (lezione) peso.set(lezione.id, (peso.get(lezione.id) ?? 0) + segnale.punti + 1);
  }
  if (dati.verdetto !== "Sicuro" && peso.size > 1) peso.delete("ia_limiti"); // utile, ma non è il trucco usato qui
  const scelte = [...peso].sort((a, b) => b[1] - a[1]).map(([id]) => id);
  for (const id of ["ia_limiti", "indirizzo", "urgenza"]) if (scelte.length < 2 && !scelte.includes(id)) scelte.push(id);
  return scelte.slice(0, 3).map((id) => impara.unita.find((unita) => unita.id === id)).filter(Boolean);
}

async function riempiPannelloImpara(pannello, dati, titolo) {
  const impara = await caricamentoImpara;
  if (!impara) { pannello.remove(); return; } // senza lezioni il pannello non serve
  const lezioni = lezioniConsigliate(impara, dati);
  const conSegnali = dati.verdetto !== "Sicuro";
  pannello.append(
    crea(titolo, "impara-titolo", conSegnali ? "Impara il trucco usato qui" : "Preparati alla prossima"),
    crea("p", "impara-frase", conSegnali
      ? "Cinque minuti adesso, e la prossima volta lo riconosci da solo."
      : "Questo messaggio non ha segnali forti. Il prossimo potrebbe averli."));
  const griglia = crea("div", "impara-lezioni"); // la prima lezione è grande, le altre più piccole
  lezioni.forEach((lezione, posizione) => {
    const principale = posizione === 0;
    const scheda = crea("article", principale ? "impara-lezione impara-principale" : "impara-lezione",
      creaImmagine(lezione.immagine, "", "impara-disegno"),
      crea("div", "",
        crea(titolo === "h2" ? "h3" : "h4", "", lezione.titolo),
        principale ? crea("p", "", lezione.in_breve) : null,
        creaCollegamento(principale ? "bottone bottone-sole bottone-grande" : "bottone bottone-chiaro bottone-piccolo",
          indirizzoLezione(lezione, dati.id), principale ? icona("libro") : null, "Approfondisci",
          crea("span", "solo-voce", `: ${lezione.titolo}`))));
    griglia.append(scheda);
  });
  pannello.append(griglia);
}

// ---------------------------------------------------------------- 3. Perché: parti evidenziate e schede

// Raccoglie i motivi di una sezione, nell'ordine in cui compaiono, con i pezzi di testo che riguardano.
// Il server manda il testo già diviso in "segmenti": ogni segmento ha l'elenco dei motivi che lo coprono.
function raccogliMotivi(segmenti) {
  const motivi = new Map(); // descrizione -> { numero, descrizione, id, pezzi, lunghezza }
  let precedenti = new Set();
  for (const segmento of segmenti) {
    const attuali = new Set(segmento.descrizioni);
    segmento.descrizioni.forEach((descrizione, posizione) => {
      if (!motivi.has(descrizione)) {
        // Se i due elenchi sono lunghi uguali, il primo motivo corrisponde alla prima descrizione, e così via
        const id = segmento.motivi.length === segmento.descrizioni.length ? segmento.motivi[posizione] : null;
        motivi.set(descrizione, { numero: motivi.size + 1, descrizione, id, pezzi: [], lunghezza: 0 });
      }
      const motivo = motivi.get(descrizione);
      motivo.lunghezza += segmento.testo.length;
      if (precedenti.has(descrizione)) motivo.pezzi[motivo.pezzi.length - 1] += segmento.testo; // continua il pezzo di prima
      else motivo.pezzi.push(segmento.testo);
    });
    precedenti = attuali;
  }
  return motivi;
}

const tinta = (motivo) => ((motivo.numero - 1) % COLORI_DISPONIBILI) + 1;

// Il testo con le parti evidenziate. Dove si sovrappongono più motivi, lo SFONDO ha il colore del
// motivo più preciso (quello che copre meno testo) e la LINEA sotto quello del motivo più ampio.
function disegnaTesto(segmenti, motivi, prefisso, classe) {
  const testo = crea("p", `evidenziato ${classe}`);
  let precedenti = new Set();
  for (const segmento of segmenti) {
    if (segmento.descrizioni.length === 0) {
      testo.append(segmento.testo);
      precedenti = new Set();
      continue;
    }
    const presenti = segmento.descrizioni.map((d) => motivi.get(d)).sort((a, b) => a.lunghezza - b.lunghezza);
    const frase = presenti.length === 1 && presenti[0].id === "frase_sospetta"; // una frase intera: solo la linea
    const evidenziato = crea("mark", "ev");
    if (!frase) evidenziato.classList.add(`tinta-${tinta(presenti[0])}`);
    if (frase || presenti.length > 1) evidenziato.classList.add("con-linea", `linea-${tinta(presenti[presenti.length - 1])}`);
    evidenziato.dataset.motivi = presenti.map((m) => `${prefisso}-${m.numero}`).join(" ");

    // Il numero si mostra solo dove un pezzo INIZIA; è un collegamento alla sua scheda
    for (const descrizione of segmento.descrizioni) {
      if (precedenti.has(descrizione)) continue;
      const motivo = motivi.get(descrizione);
      const numero = creaCollegamento(`numero tinta-${tinta(motivo)}`, `#${prefisso}-${motivo.numero}`, String(motivo.numero));
      numero.setAttribute("aria-label", `Vai alla spiegazione ${motivo.numero}`);
      evidenziato.append(numero);
    }
    evidenziato.append(segmento.testo);
    testo.append(evidenziato);
    precedenti = new Set(segmento.descrizioni);
  }
  return testo;
}

function tra(pezzo) { // «pezzo», accorciato se è una frase lunga
  const pulito = pezzo.trim().replace(/\s+/g, " ");
  return `«${pulito.length > 70 ? `${pulito.slice(0, 70)}…` : pulito}»`;
}

// Una scheda: stesso colore e stesso numero del pezzo evidenziato, poi la spiegazione e l'approfondimento
function schedaMotivo(motivo, prefisso, titolo, inIndirizzo) {
  const scheda = crea("li", `motivo tinta-${tinta(motivo)}`);
  scheda.id = `${prefisso}-${motivo.numero}`;
  scheda.tabIndex = -1;
  const pezzi = [...new Set(motivo.pezzi.map(tra))].slice(0, 3).join(", ");
  // Le descrizioni delle regole finiscono con le parole trovate, che qui sono già nel titolo della scheda
  const descrizione = motivo.descrizione.replace(/: «[^]*»$/, "");
  scheda.append(
    crea("div", "motivo-testa", crea("span", "numero", String(motivo.numero)),
      crea(titolo, inIndirizzo ? "indirizzo" : "", pezzi)),
    crea("p", "", `${descrizione}.`));
  if (motivo.id) scheda.dataset.motivo = motivo.id;
  return scheda;
}

async function aggiungiApprofondimenti(sezione, idAnalisi) {
  const impara = await caricamentoImpara;
  if (!impara) return;
  for (const scheda of sezione.querySelectorAll("[data-motivo]")) {
    const lezione = lezionePerMotivo(impara, scheda.dataset.motivo);
    if (!lezione) continue;
    scheda.append(creaCollegamento("motivo-lezione", indirizzoLezione(lezione, idAnalisi),
      icona("libro"), `Approfondisci: ${lezione.titolo}`));
  }
}

// Passando sopra una scheda si accende il suo pezzo di testo, e viceversa. È solo un aiuto in più:
// il legame tra i due è già scritto con il numero.
function collegaPezziESchede(sezione) {
  const accendi = (nomi, acceso) => {
    for (const nome of nomi) {
      sezione.querySelector(`#${nome}`)?.classList.toggle("acceso", acceso);
      for (const pezzo of sezione.querySelectorAll(`mark[data-motivi~="${nome}"]`)) pezzo.classList.toggle("acceso", acceso);
    }
  };
  for (const elemento of sezione.querySelectorAll(".motivo, mark.ev")) {
    const nomi = elemento.dataset.motivi ? elemento.dataset.motivi.split(" ") : [elemento.id];
    for (const [evento, acceso] of [["mouseenter", true], ["mouseleave", false], ["focusin", true], ["focusout", false]]) {
      elemento.addEventListener(evento, () => accendi(nomi, acceso));
    }
  }
  for (const numero of sezione.querySelectorAll("mark .numero")) {
    numero.addEventListener("click", (evento) => { // porta alla scheda senza cambiare l'indirizzo della pagina
      evento.preventDefault();
      const scheda = sezione.querySelector(numero.getAttribute("href"));
      scheda.scrollIntoView({ block: "center" });
      scheda.focus({ preventScroll: true });
    });
  }
}

// I fattori del modello sul nome del sito: barre verso destra se aumentano il rischio, verso sinistra
// se lo riducono. La lunghezza è il contributo calcolato dal modello (valori SHAP, RF-06).
function graficoFattori(fattori, titolo) {
  const massimo = Math.max(...fattori.map((f) => Math.abs(f.contributo)), 0.01);
  const righe = crea("ul", "fattori");
  for (const fattore of fattori) {
    const aumenta = fattore.effetto === "aumenta il rischio";
    const barra = crea("span", aumenta ? "fattore-barra aumenta" : "fattore-barra riduce");
    barra.style.width = `${Math.max(4, (Math.abs(fattore.contributo) / massimo) * 50)}%`;
    righe.append(crea("li", "",
      crea("span", "fattore-nome", `${fattore.descrizione}: `, crea("strong", "", fattore.valore)),
      crea("span", "fattore-asse", barra),
      crea("span", "fattore-effetto", `${aumenta ? "Aumenta" : "Riduce"} il rischio, effetto ${fattore.forza}`)));
  }
  return crea("div", "fattori-riquadro",
    crea(titolo, "", "Che cosa ha guardato l'intelligenza artificiale nel nome del sito"),
    crea("p", "fattori-legenda", "Le barre verso destra aumentano il rischio, quelle verso sinistra lo riducono."), righe);
}

function sezioneContenuto({ prefisso, nomeIcona, nome, parte, somma, inIndirizzo, seVuoto }, titolo, sotto) {
  const motivi = raccogliMotivi(parte.segmenti);
  const sezione = crea("section", "perche",
    crea("div", "perche-testa", icona(nomeIcona), crea(titolo, "", nome),
      crea("p", "perche-rischio", crea("strong", "", `Rischio ${parte.punteggio} su 100`), ` (${somma})`)));
  const quadro = crea("div", "perche-quadro",
    disegnaTesto(parte.segmenti, motivi, prefisso, inIndirizzo ? "indirizzo" : "messaggio"));
  const schede = motivi.size === 0 ? crea("p", "nessun-segnale", icona("spunta"), seVuoto)
    : crea("ol", "motivi", ...[...motivi.values()].map((m) => schedaMotivo(m, prefisso, sotto, inIndirizzo)));
  sezione.append(crea("div", "perche-corpo", quadro, schede));
  if (parte.fattori_modello?.length) sezione.append(graficoFattori(parte.fattori_modello, sotto));
  return sezione;
}

// Tutte le sezioni "perché": prima il messaggio, poi il link inserito, poi i link trovati nel messaggio
function sezioniPerche(dati, titolo, sotto) {
  const { url: link, testo } = dati.spiegazione;
  const sezioni = [];
  const conRegole = (punti) => (punti > 0 ? `, ${punti} dai segnali trovati` : "");
  if (testo) {
    sezioni.push(sezioneContenuto({
      prefisso: "testo", nomeIcona: "messaggio", nome: "Il messaggio", parte: testo, inIndirizzo: false,
      somma: `${testo.punteggio_modello} dall'intelligenza artificiale${conRegole(testo.punti_regole)}`,
      seVuoto: "Nessun elemento sospetto trovato nel messaggio.",
    }, titolo, sotto));
  }
  const inserito = (l) => l.origine === "indirizzo inserito";
  [...link.filter(inserito), ...link.filter((l) => !inserito(l))].forEach((parte, posizione) => {
    sezioni.push(sezioneContenuto({
      prefisso: `link${posizione + 1}`, nomeIcona: "link", parte, inIndirizzo: true,
      nome: inserito(parte) ? "Il link che hai inserito" : "Il link dentro il messaggio",
      somma: `${parte.punteggio_modello} dall'intelligenza artificiale${conRegole(parte.punti_regole)}`,
      seVuoto: "Nessun elemento sospetto trovato nell'indirizzo.",
    }, titolo, sotto));
  });
  return sezioni;
}

// ---------------------------------------------------------------- 4. Come si arriva al punteggio

function comeSiArriva(dati) {
  const spiegazione = dati.spiegazione;
  const parti = spiegazione.url.length + (spiegazione.testo ? 1 : 0);
  let frase = "Il punteggio va da 0 a 100 e somma la valutazione dell'intelligenza artificiale e i segnali trovati";
  if (parti > 1) {
    frase += ". Quando ci sono più parti, vale la più alta";
    if (spiegazione.bonus_concordanza) frase += "; qui si aggiungono 10 punti perché sono sospetti sia il messaggio sia il link";
  }
  return crea("p", "come-si-arriva", icona("bilancia"), `${frase}.`);
}

// ---------------------------------------------------------------- Tutto insieme

// Disegna un risultato completo dentro "contenitore". livello è il titolo da cui partire (1 = <h1>):
// nella Cronologia il titolo della pagina è già un altro, quindi si parte da 2.
function disegnaRisultato(contenitore, dati, livello = 1) {
  const [titolo, sotto, ancora] = [`h${livello}`, `h${livello + 1}`, `h${livello + 2}`];
  const assistente = pannelloAssistente(sotto);
  const impara = crea("section", "pannello impara-pannello");
  const parti = [
    crea("div", "riga-verdetto", pannelloVerdetto(dati, titolo), assistente),
    crea("div", "riga-scelte", pannelloAzioni(dati, sotto), impara),
  ];

  // Avviso sui dati personali nascosti (RNF-16, RNF-17)
  const nascosti = dati.descrizione_dati_nascosti
    ? crea("p", "avviso-privacy", icona("maschera"), `Prima dell'analisi abbiamo nascosto: ${dati.descrizione_dati_nascosti}.`) : null;
  const perche = crea("div", "blocco-perche",
    crea("div", "blocco-perche-testa", crea(sotto, "titolo-sezione", "Perché questo verdetto"),
      crea("p", "", "Ogni parte evidenziata ha un colore e un numero: li ritrovi nella sua spiegazione.")), nascosti);
  if (dati.spiegazione) {
    perche.append(...sezioniPerche(dati, ancora, `h${Math.min(6, livello + 3)}`), comeSiArriva(dati));
    if (!perche.querySelector(".ev")) {
      perche.querySelector(".blocco-perche-testa p").textContent = "Nessuna parte ha fatto scattare un segnale: qui sotto non c'è niente di evidenziato.";
    }
  } else { // solo le analisi fatte con le prime versioni, che non salvavano le parti evidenziate
    perche.querySelector(".blocco-perche-testa p").textContent = "Questa analisi è stata fatta con una versione precedente, senza le parti evidenziate.";
    perche.append(crea("div", "perche", crea("p", "messaggio evidenziato", dati.testo ?? ""), crea("p", "indirizzo evidenziato", dati.url ?? "")));
  }
  parti.push(perche);

  contenitore.replaceChildren(...parti);
  for (const sezione of contenitore.querySelectorAll(".perche")) collegaPezziESchede(sezione);
  riempiPannelloImpara(impara, dati, sotto);
  aggiungiApprofondimenti(contenitore, dati.id);
  attendiSpiegazione(dati.id, assistente);
}
