// Gli esempi da provare nelle lezioni. Ogni lezione ne ha uno, descritto in data/impara.json nel campo "prova".
// I tipi sono sette:
//   trova      premere le parti sospette di un messaggio
//   scegli     domande con una sola risposta giusta
//   confronto  lo stesso messaggio in due versioni
//   indirizzo  trovare il pezzo di un indirizzo che dice di chi è il sito
//   svela      scoprire dove porta un link accorciato
//   soglia     spostare la soglia e vedere falsi allarmi e truffe sfuggite
//   storia     decidere che cosa fare, un passo alla volta
//
// ACCESSIBILITÀ (RNF-09): tutto si usa anche con la tastiera (Tab per spostarsi, Invio o Spazio per premere);
// le risposte compaiono in una riga "role=status", che i lettori di schermo leggono da soli;
// giusto e sbagliato hanno sempre un'icona e una parola, non solo un colore.
//
// PRIVACY: qui non si salva niente, né sul server né nel browser. Ricaricando la pagina si ricomincia.

function disegnaProva(prova) {
  const titolo = crea("h3", "", prova.titolo);
  const istruzioni = crea("p", "prova-istruzioni", prova.istruzioni ?? "Scegli che cosa fare: la storia va avanti da lì.");
  const campo = crea("div", "prova-campo");
  const disegni = { trova: provaTrova, scegli: provaScegli, confronto: provaConfronto, indirizzo: provaIndirizzo,
    svela: provaSvela, soglia: provaSoglia, storia: provaStoria };
  disegni[prova.tipo](prova, campo);
  return crea("section", `prova prova-${prova.tipo}`, crea("div", "prova-testa", icona("bersaglio"), crea("div", "", titolo, istruzioni)), campo);
}

// ---------------------------------------------------------------- Pezzi comuni

// La riga che commenta quello che hai fatto. tono: "giusto", "sbagliato", "attento" oppure "neutro"
const ICONE_TONO = { giusto: "spunta", sbagliato: "croce", attento: "attenzione", neutro: "lampadina" };
const PAROLE_TONO = { giusto: "Esatto. ", sbagliato: "Non proprio. ", attento: "Attenzione. ", neutro: "" };

function creaRisposta() {
  const riga = crea("div", "risposta");
  riga.setAttribute("role", "status");
  return riga;
}
function rispondi(riga, tono, testo, parola = PAROLE_TONO[tono]) {
  riga.className = `risposta risposta-${tono}`;
  riga.replaceChildren(icona(ICONE_TONO[tono]), crea("p", "", parola ? crea("strong", "", parola) : null, testo));
}

// Una parte di frase che si può premere. Non usiamo <button> perché non va a capo insieme al resto del
// testo: è uno <span> con il ruolo di pulsante, che risponde anche a Invio e Spazio.
function creaPezzoPremibile(testo, quandoPremuto) {
  const pezzo = crea("span", "pezzo", testo);
  pezzo.setAttribute("role", "button");
  pezzo.tabIndex = 0;
  pezzo.addEventListener("click", quandoPremuto);
  pezzo.addEventListener("keydown", (evento) => {
    if (evento.key !== "Enter" && evento.key !== " ") return;
    evento.preventDefault(); // altrimenti Spazio farebbe scorrere la pagina
    quandoPremuto();
  });
  return pezzo;
}

// Un indirizzo web che può andare a capo solo dopo una barra: così i nomi restano interi sulla stessa riga
function indirizzoIntero(classe, indirizzo) {
  return crea("span", classe, ...indirizzo.match(/[^/]+\/*/g).flatMap((pezzo) => [pezzo, document.createElement("wbr")]));
}

// La cornice di un messaggio: un SMS, una chat o un'email
function creaCornice(tipo, mittente, oggetto, ...contenuto) {
  const testa = crea("figcaption", "", icona("messaggio"),
    crea("span", "", crea("strong", "", mittente), oggetto ? crea("span", "cornice-oggetto", oggetto) : null));
  return crea("figure", `cornice cornice-${tipo}`, testa, crea("blockquote", "", ...contenuto));
}

// ---------------------------------------------------------------- trova

function provaTrova(prova, campo) {
  const daTrovare = prova.pezzi.filter((pezzo) => pezzo.indizio).length;
  const trovati = new Set();
  const conteggio = crea("p", "conteggio");
  const risposta = creaRisposta();
  rispondi(risposta, "neutro", "Le parti sottolineate si possono premere. Non tutte sono sospette.");

  const aggiorna = () => { conteggio.textContent = `Trovati ${trovati.size} su ${daTrovare}`; };
  const premi = (pulsante, pezzo) => {
    pulsante.classList.add(pezzo.indizio ? "pezzo-trovato" : "pezzo-innocuo");
    if (pezzo.indizio) {
      trovati.add(pezzo);
      const finito = trovati.size === daTrovare;
      rispondi(risposta, "giusto", finito ? `${pezzo.nota} Li hai trovati tutti! ${prova.finale}` : pezzo.nota);
    } else {
      rispondi(risposta, "neutro", pezzo.nota, "Questo non è un indizio sicuro. ");
    }
    aggiorna();
  };

  const pulsanti = [];
  const contenuto = prova.pezzi.map((pezzo) => {
    if (!pezzo.nota) return pezzo.t;
    const pulsante = creaPezzoPremibile(pezzo.t, () => premi(pulsante, pezzo));
    pulsanti.push([pulsante, pezzo]);
    return pulsante;
  });
  const mostra = creaBottone("bottone-chiaro bottone-piccolo", "occhio", "Mostra gli indizi", () => {
    for (const [pulsante, pezzo] of pulsanti) {
      if (!pezzo.indizio) continue;
      pulsante.classList.add("pezzo-trovato");
      trovati.add(pezzo);
    }
    aggiorna();
    rispondi(risposta, "neutro", `Sono le parti colorate: premile per leggere perché. ${prova.finale}`);
  });
  aggiorna();
  campo.append(creaCornice(prova.cornice, prova.mittente, prova.oggetto, ...contenuto),
    crea("div", "prova-lato", conteggio, risposta, mostra));
}

// ---------------------------------------------------------------- scegli

function provaScegli(prova, campo) {
  let posizione = 0;
  let giuste = 0;

  function mostraDomanda(spostaAttenzione) {
    const domanda = prova.domande[posizione];
    const testo = crea("p", "domanda", domanda.testo);
    testo.tabIndex = -1;
    const risposta = creaRisposta();
    const avanti = crea("div", "azioni");
    const pulsanti = domanda.opzioni.map((opzione) => {
      const pulsante = creaBottone("opzione", null, prova.indirizzi ? indirizzoIntero("indirizzo", opzione.t) : opzione.t, () => {
        for (const altro of pulsanti) altro.disabled = true;     // una risposta sola per domanda
        pulsante.classList.add(opzione.giusta ? "opzione-giusta" : "opzione-sbagliata");
        pulsante.append(icona(opzione.giusta ? "spunta" : "croce"));
        if (opzione.giusta) {
          giuste += 1;
        } else { // mostriamo anche qual era la risposta giusta
          const corretta = pulsanti[domanda.opzioni.findIndex((o) => o.giusta)];
          corretta.classList.add("opzione-giusta");
          corretta.append(icona("spunta"));
        }
        rispondi(risposta, opzione.giusta ? "giusto" : "sbagliato", opzione.nota);
        const ultima = posizione === prova.domande.length - 1;
        const prosegui = creaBottone("bottone-fucsia", ultima ? "bersaglio" : "avanti", ultima ? "Vedi com'è andata" : "Avanti",
          () => { posizione += 1; if (ultima) mostraFine(); else mostraDomanda(true); });
        avanti.append(prosegui);
        prosegui.focus({ preventScroll: true });
      });
      return pulsante;
    });
    campo.replaceChildren(crea("p", "conteggio", `Domanda ${posizione + 1} di ${prova.domande.length}`), testo,
      crea("div", prova.indirizzi ? "opzioni opzioni-colonna" : "opzioni", ...pulsanti), risposta, avanti);
    if (spostaAttenzione) testo.focus({ preventScroll: true });
  }

  function mostraFine() {
    const totale = prova.domande.length;
    const risposta = creaRisposta();
    campo.replaceChildren(risposta, crea("div", "azioni",
      creaBottone("bottone-chiaro", "ricarica", "Riprova", () => { posizione = 0; giuste = 0; mostraDomanda(true); })));
    rispondi(risposta, giuste === totale ? "giusto" : "neutro", giuste === totale
      ? "Nessun errore: hai capito il trucco." : "Rileggi i segnali qui sotto e riprova: la seconda volta è più facile.",
    `${giuste} risposte giuste su ${totale}. `);
  }
  mostraDomanda(false);
}

// ---------------------------------------------------------------- confronto

function provaConfronto(prova, campo) {
  const spazio = crea("div");
  const nota = creaRisposta();
  const pulsanti = prova.versioni.map((versione, posizione) => creaBottone("interruttore", null, versione.nome, () => mostra(posizione)));

  function mostra(posizione) {
    const versione = prova.versioni[posizione];
    pulsanti.forEach((pulsante, i) => pulsante.setAttribute("aria-pressed", String(i === posizione)));
    spazio.replaceChildren(creaCornice(prova.cornice, prova.mittente, prova.oggetto,
      ...versione.pezzi.map((pezzo) => (pezzo.indizio ? crea("mark", "pezzo-segnato", pezzo.t) : pezzo.t))));
    rispondi(nota, "neutro", versione.nota);
  }
  campo.append(crea("div", "", crea("div", "interruttori", ...pulsanti), spazio), crea("div", "prova-lato", nota));
  mostra(0);
}

// ---------------------------------------------------------------- indirizzo

function provaIndirizzo(prova, campo) {
  let posizione = 0;

  function mostraEsempio(spostaAttenzione) {
    const esempio = prova.esempi[posizione];
    const risposta = creaRisposta();
    const avanti = crea("div", "azioni");
    const riga = crea("div", "indirizzo-pezzi indirizzo", ...esempio.pezzi.map((pezzo) => {
      const pulsante = crea("button", "pezzo-indirizzo", pezzo.t);
      pulsante.type = "button";
      pulsante.addEventListener("click", () => {
        pulsante.classList.add(pezzo.indizio ? "pezzo-vero" : "pezzo-provato");
        rispondi(risposta, pezzo.indizio ? "giusto" : "sbagliato", pezzo.nota.replace(/^Giusto\. /, ""));
        if (!pezzo.indizio || avanti.childElementCount > 0) return;
        const ultimo = posizione === prova.esempi.length - 1;
        avanti.append(creaBottone("bottone-fucsia", ultimo ? "ricarica" : "avanti", ultimo ? "Ricomincia" : "Prossimo indirizzo",
          () => { posizione = ultimo ? 0 : posizione + 1; mostraEsempio(true); }));
      });
      return pulsante;
    }));
    campo.replaceChildren(crea("p", "conteggio", `Indirizzo ${posizione + 1} di ${prova.esempi.length}`), riga, risposta, avanti);
    if (spostaAttenzione) riga.firstElementChild.focus({ preventScroll: true });
  }
  mostraEsempio(false);
}

// ---------------------------------------------------------------- svela

function provaSvela(prova, campo) {
  campo.append(crea("ul", "da-svelare", ...prova.link.map((link) => {
    const risposta = creaRisposta();
    const pulsante = creaBottone("bottone-fucsia bottone-piccolo", "occhio", "Scopri dove porta", () => {
      pulsante.remove();
      rispondi(risposta, link.male ? "attento" : "giusto", link.nota, link.male ? "Pericoloso. " : "Innocuo. ");
      risposta.prepend(crea("p", "destinazione", indirizzoIntero("indirizzo", link.nascosto)));
    });
    pulsante.append(crea("span", "solo-voce", ` ${link.visibile}`));
    return crea("li", "", crea("p", "link-corto", indirizzoIntero("indirizzo", link.visibile)), pulsante, risposta);
  })));
}

// ---------------------------------------------------------------- soglia

function provaSoglia(prova, campo) {
  const truffe = prova.messaggi.filter((m) => m.truffa);
  const veri = prova.messaggi.filter((m) => !m.truffa);
  const linea = crea("span", "soglia-linea");
  const punti = prova.messaggi.map((messaggio) => {
    const punto = crea("span", messaggio.truffa ? "punto punto-truffa" : "punto punto-vero", icona(messaggio.truffa ? "croce" : "spunta"));
    punto.style.left = `${messaggio.punteggio}%`;
    return punto;
  });
  const grafico = crea("div", "soglia-grafico", linea, ...punti);
  grafico.setAttribute("aria-hidden", "true"); // gli stessi dati sono scritti nelle due frasi sotto

  const cursore = crea("input");
  Object.assign(cursore, { type: "range", min: 0, max: 100, step: 1, value: prova.iniziale, id: "cursore-soglia" });
  const valore = crea("strong");
  const etichetta = crea("label", "", "Segnala i messaggi da ", valore, " punti in su");
  etichetta.htmlFor = cursore.id;
  const fermate = crea("p");
  const allarmi = crea("p");
  const esito = crea("div", "soglia-esito", fermate, allarmi);
  esito.setAttribute("role", "status");

  function aggiorna() {
    const soglia = Number(cursore.value);
    const presi = truffe.filter((m) => m.punteggio >= soglia).length;
    const sfuggite = truffe.length - presi;
    const falsi = veri.filter((m) => m.punteggio >= soglia).length;
    valore.textContent = cursore.value;
    linea.style.left = `${soglia}%`;
    prova.messaggi.forEach((m, i) => punti[i].classList.toggle("segnalato", m.punteggio >= soglia));
    fermate.replaceChildren(icona("croce"), crea("span", "", crea("strong", "", `${presi} truffe su ${truffe.length} `),
      sfuggite === 0 ? "segnalate: tutte" : `segnalate, ${sfuggite === 1 ? "1 sfuggita" : `${sfuggite} sfuggite`}`));
    allarmi.replaceChildren(icona("spunta"), crea("span", "", crea("strong", "", `${falsi} messaggi veri su ${veri.length} `),
      falsi === 0 ? "segnalati per errore: nessun falso allarme" : "segnalati per errore: falsi allarmi"));
  }
  cursore.addEventListener("input", aggiorna);
  aggiorna();
  const estremi = crea("p", "soglia-estremi", crea("span", "", "0: sembra innocuo"), crea("span", "", "100: sembra una truffa"));
  campo.append(crea("div", "", grafico, estremi), crea("div", "soglia-comando", etichetta, cursore), esito, crea("p", "prova-nota", prova.nota));
}

// ---------------------------------------------------------------- storia

function provaStoria(prova, campo) {
  function mostraScena(nome, spostaAttenzione) {
    const scena = prova.scene[nome];
    const testo = crea("p", "domanda", scena.testo);
    testo.tabIndex = -1;
    const parti = [];
    if (scena.messaggio) parti.push(creaCornice(scena.cornice, scena.mittente, null, scena.messaggio));
    if (scena.scelte) {
      parti.push(crea("div", "prova-lato", testo, crea("div", "opzioni opzioni-colonna",
        ...scena.scelte.map((scelta) => creaBottone("opzione", null, scelta.t, () => mostraScena(scelta.vai, true))))));
    } else {
      const tono = { bene: "giusto", male: "sbagliato", attento: "attento" }[scena.esito];
      const parola = { bene: "Ben fatto. ", male: "Ci sei cascato. ", attento: "Quasi. " }[scena.esito];
      const risposta = creaRisposta();
      rispondi(risposta, tono, scena.testo, parola);
      risposta.tabIndex = -1;
      parti.push(crea("div", "prova-lato", risposta, crea("div", "azioni",
        creaBottone("bottone-chiaro", "ricarica", "Ricomincia la storia", () => mostraScena(prova.inizio, true)))));
    }
    campo.replaceChildren(...parti);
    campo.classList.toggle("una-colonna", parti.length === 1);
    if (spostaAttenzione) (scena.scelte ? testo : campo.querySelector(".risposta")).focus({ preventScroll: true });
  }
  mostraScena(prova.inizio, false);
}
