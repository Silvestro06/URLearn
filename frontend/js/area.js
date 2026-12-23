// La pagina di un'area (area.html?area=trucchi#urgenza): a sinistra le lezioni dell'area, a destra quella scelta.
// I testi sono in data/impara.json; gli esempi da provare li disegna interattivi.js.
// Usa le funzioni di comune.js. Tutti i testi entrano come testo, mai come HTML (RNF-14).

const parametri = new URLSearchParams(window.location.search);
const SCHERMO_LARGO = window.matchMedia("(min-width: 62.01rem)"); // elenco e lezione affiancati

// Chi arriva da un risultato (area.html?area=trucchi&da=analizza-12) può tornarci con un pulsante (RF-17)
const provenienza = /^(analizza|cronologia)-(\d+)$/.exec(parametri.get("da") ?? "");
const indirizzoRitorno = provenienza ? `${provenienza[1]}.html?id=${provenienza[2]}` : null;

const boxLezioni = document.getElementById("lezioni");
const boxLezione = document.getElementById("lezione");

let area = null;       // l'area di questa pagina
let lezioni = [];      // le sue lezioni, nell'ordine del file

function elenco(voci, nomeIcona, classe) {
  return crea("ul", classe, ...voci.map((voce) => crea("li", "", icona(nomeIcona), crea("span", "", voce))));
}

// L'indirizzo di una lezione. Teniamo il parametro "da", così il ritorno al risultato resta sempre disponibile
function indirizzoLezione(lezione) {
  const nuovi = new URLSearchParams({ area: area.id });
  if (parametri.has("da")) nuovi.set("da", parametri.get("da"));
  return `area.html?${nuovi}#${lezione.id}`;
}

// ---------------------------------------------------------------- L'elenco delle lezioni

function disegnaElencoLezioni() {
  boxLezioni.replaceChildren(crea("ul", "", ...lezioni.map((lezione) => {
    const voce = creaCollegamento("lezione-voce", indirizzoLezione(lezione),
      creaImmagine(lezione.immagine), crea("span", "", lezione.titolo));
    voce.dataset.id = lezione.id;
    return crea("li", "", voce);
  })));
}

// ---------------------------------------------------------------- Una lezione

function sezione(classe, titolo, ...contenuto) {
  return crea("section", `lezione-sezione ${classe}`.trim(), crea("h3", "", titolo), ...contenuto);
}

function disegnaLezione(lezione) {
  const titolo = crea("h2", "titolone", lezione.titolo);
  titolo.id = "titolo-lezione";

  const testa = crea("div", "lezione-testa",
    crea("div", "", titolo, crea("p", "in-breve", lezione.in_breve)),
    creaImmagine(lezione.immagine, lezione.immagine_alt));

  const passi = crea("ol", "passi", ...lezione.passi.map((passo) => crea("li", "",
    crea("strong", "", passo.titolo), crea("p", "", passo.testo))));

  // RNF-10: nessuna parola difficile senza spiegazione
  const termini = crea("dl", "termini", ...lezione.termini.flatMap((termine) => [
    crea("dt", "", termine.nome), crea("dd", "", termine.spiegazione)]));

  const parti = [
    testa,
    crea("div", "lezione-colonne",
      sezione("", "Che cosa succede", ...lezione.paragrafi.map((testo) => crea("p", "", testo))),
      sezione("", lezione.titolo_passi, passi)),
    disegnaProva(lezione.prova), // in interattivi.js
    crea("div", "lezione-colonne",
      sezione("indizi", "I segnali da cercare", elenco(lezione.indizi, "occhio", "elenco-icone")),
      sezione("difese", "Come difenderti", elenco(lezione.come_difendersi, "scudo", "elenco-icone"))),
    sezione("parole", lezione.termini.length === 1 ? "Una parola da conoscere" : "Le parole da conoscere", termini),
  ];
  if (lezione.lo_sapevi) {
    parti.push(crea("p", "lo-sapevi", icona("lampadina"),
      crea("span", "", crea("strong", "", "Lo sapevi? "), lezione.lo_sapevi.testo, crea("small", "", ` Fonte: ${lezione.lo_sapevi.fonte}.`))));
  }

  // In fondo: la lezione dopo (oppure le altre aree) e il ritorno al risultato da cui si è partiti
  const seguente = lezioni[lezioni.indexOf(lezione) + 1];
  parti.push(crea("div", "azioni lezione-fine",
    seguente ? creaCollegamento("bottone bottone-grande bottone-fucsia", indirizzoLezione(seguente), "Prossima lezione", icona("avanti"),
      crea("span", "solo-voce", `: ${seguente.titolo}`))
      : creaCollegamento("bottone bottone-grande bottone-fucsia", "impara.html", "Scegli un'altra area", icona("avanti")),
    indirizzoRitorno
      ? creaCollegamento("bottone bottone-grande bottone-mandarino", indirizzoRitorno, icona("lente"), "Torna al risultato")
      : creaCollegamento("bottone bottone-grande bottone-mandarino", "analizza.html", icona("lente"), "Controlla un messaggio")));

  boxLezione.replaceChildren(...parti);
  document.title = `${lezione.titolo} – URLearn`;
  for (const voce of boxLezioni.querySelectorAll(".lezione-voce")) {
    if (voce.dataset.id === lezione.id) voce.setAttribute("aria-current", "page");
    else voce.removeAttribute("aria-current");
  }
}

// La lezione è scritta nell'indirizzo, dopo il simbolo #. Senza, si parte dalla prima.
function mostraLezioneRichiesta() {
  const trovata = lezioni.find((lezione) => `#${lezione.id}` === window.location.hash);
  if (!trovata) {
    // Nessuna lezione richiesta. Se ce n'è già una sulla pagina (per esempio dopo "Vai alla lezione") resta quella
    if (boxLezione.childElementCount === 0) disegnaLezione(lezioni[0]);
    return;
  }
  disegnaLezione(trovata);
  // Su uno schermo largo la lezione si vede già accanto all'elenco: la pagina si sposta solo se serve
  if (!SCHERMO_LARGO.matches || boxLezione.getBoundingClientRect().top < 0) boxLezione.scrollIntoView({ behavior: "instant" });
  boxLezione.focus({ preventScroll: true });
}

// ---------------------------------------------------------------- "Ci sei già cascato?"

function disegnaSoccorso(soccorso) {
  const titolo = crea("h2", "", soccorso.titolo);
  titolo.id = "titolo-soccorso";
  const passi = soccorso.passi.map((passo) => {
    const scheda = crea("li", "", crea("h3", "", passo.se), crea("p", "", passo.fai));
    if (passo.collegamento) {
      const esterno = creaCollegamento("", passo.collegamento, passo.testo_collegamento);
      esterno.rel = "noopener noreferrer";
      scheda.append(crea("p", "", esterno));
    }
    return scheda;
  });
  document.getElementById("soccorso").replaceChildren(crea("div", "dentro", titolo, crea("ul", "", ...passi)));
}

// ---------------------------------------------------------------- All'apertura della pagina

async function caricaArea() {
  const { ok, dati } = await chiediAlServer(LEZIONI);
  area = ok ? dati.categorie.find((categoria) => categoria.id === parametri.get("area")) ?? dati.categorie[0] : null;
  if (!area) {
    const errore = document.getElementById("messaggio-errore");
    errore.textContent = "Non riesco a caricare le lezioni. Ricarica la pagina tra poco.";
    errore.hidden = false;
    return;
  }
  lezioni = dati.unita.filter((unita) => unita.categoria === area.id);
  document.getElementById("fascia-area").classList.add(`area-${area.colore}`);
  document.getElementById("titolo-area").textContent = area.titolo;
  document.getElementById("introduzione-area").textContent = area.introduzione;
  document.getElementById("disegno-area").src = area.immagine;
  if (indirizzoRitorno) {
    const pulsante = document.getElementById("torna-risultato");
    pulsante.href = indirizzoRitorno;
    pulsante.hidden = false;
  }
  disegnaElencoLezioni();
  disegnaSoccorso(dati.soccorso);
  mostraLezioneRichiesta();
}

window.addEventListener("hashchange", mostraLezioneRichiesta);
caricaArea();
