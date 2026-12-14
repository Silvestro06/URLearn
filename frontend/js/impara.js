// Pagina Impara (impara.html): disegna le unità formative lette da data/impara.json (RF-16).
// Ogni unità ha un'ancora: impara.html#urgenza porta direttamente all'unità "La fretta" (RF-17).
// Usa chiediAlServer di comune.js. Tutti i testi entrano con textContent (protezione XSS, RNF-14).

function elemento(tag, testo, classe) {
  const nuovo = document.createElement(tag);
  if (testo !== undefined) nuovo.textContent = testo;
  if (classe) nuovo.className = classe;
  return nuovo;
}

function elenco(voci, classe) {
  const lista = elemento("ul", undefined, classe);
  for (const voce of voci) lista.append(elemento("li", voce));
  return lista;
}

// L'indice in alto: le categorie e, sotto ciascuna, i titoli delle unità (sono collegamenti)
function disegnaIndice(dati) {
  const lista = elemento("ul", undefined, "indice-categorie");
  for (const categoria of dati.categorie) {
    const voce = elemento("li");
    voce.append(elemento("strong", categoria.titolo));
    const sottolista = elemento("ul");
    for (const unita of dati.unita.filter((u) => u.categoria === categoria.id)) {
      const collegamento = elemento("a", unita.titolo);
      collegamento.href = `#${unita.id}`;
      const riga = elemento("li");
      riga.append(collegamento);
      sottolista.append(riga);
    }
    voce.append(sottolista);
    lista.append(voce);
  }
  document.getElementById("indice-contenuto").replaceChildren(lista);
}

// Una unità: titolo, frase in breve, parole difficili spiegate, testo, esempio, indizi, consigli
function disegnaUnita(unita) {
  const articolo = elemento("article", undefined, "unita");
  articolo.id = unita.id;
  articolo.tabIndex = -1; // così può ricevere l'attenzione quando ci si arriva da un collegamento
  articolo.append(elemento("h3", unita.titolo), elemento("p", unita.in_breve, "in-breve"));

  for (const termine of unita.termini) { // RNF-10: niente termini tecnici senza spiegazione
    const box = elemento("p", undefined, "termine");
    box.append(elemento("strong", `Cosa vuol dire «${termine.nome}»? `), document.createTextNode(termine.spiegazione));
    articolo.append(box);
  }
  for (const paragrafo of unita.paragrafi) articolo.append(elemento("p", paragrafo));

  if (unita.esempio) {
    const figura = elemento("figure", undefined, "esempio");
    figura.append(elemento("figcaption", "Esempio di messaggio"), elemento("blockquote", unita.esempio));
    articolo.append(figura);
  }
  if (unita.indizi?.length) articolo.append(elemento("h4", "Gli indizi"), elenco(unita.indizi));
  articolo.append(elemento("h4", "Come difenderti"), elenco(unita.come_difendersi, "difese"));

  const suIndice = elemento("a", "↑ Torna all'indice", "torna-indice");
  suIndice.href = "#indice";
  const piede = elemento("p");
  piede.append(suIndice);
  articolo.append(piede);
  return articolo;
}

function disegnaUnitaPerCategoria(dati) {
  const contenitore = document.getElementById("unita");
  contenitore.replaceChildren();
  for (const categoria of dati.categorie) {
    const sezione = elemento("section", undefined, "categoria");
    sezione.setAttribute("aria-labelledby", `categoria-${categoria.id}`);
    const titolo = elemento("h2", categoria.titolo);
    titolo.id = `categoria-${categoria.id}`;
    sezione.append(titolo, elemento("p", categoria.introduzione, "introduzione"));
    for (const unita of dati.unita.filter((u) => u.categoria === categoria.id)) sezione.append(disegnaUnita(unita));
    contenitore.append(sezione);
  }
}

// Se l'indirizzo è impara.html#urgenza, portiamo la pagina all'unità "urgenza" (RF-17).
// Va fatto a mano: quando il browser ha aperto la pagina, le unità non erano ancora state disegnate.
function vaiAllUnitaRichiesta() {
  const id = decodeURIComponent(window.location.hash.slice(1));
  const unita = id ? document.getElementById(id) : null;
  if (unita) {
    unita.scrollIntoView();
    unita.focus({ preventScroll: true });
  }
}

// Se arriviamo da una pagina di risultati (con "Approfondisci"), offriamo di tornare indietro
function mostraTornaIndietro() {
  if (!document.referrer || !window.location.hash) return;
  const provenienza = new URL(document.referrer);
  const daRisultato = provenienza.origin === window.location.origin
    && /(^\/$|index\.html$|analisi\.html$)/.test(provenienza.pathname);
  if (!daRisultato) return;
  document.getElementById("torna-indietro").hidden = false;
  document.getElementById("pulsante-indietro").addEventListener("click", () => window.history.back());
}

async function caricaImpara() {
  const { ok, dati } = await chiediAlServer("data/impara.json");
  if (!ok) {
    const errore = document.getElementById("messaggio-errore");
    errore.textContent = "Non riesco a caricare i contenuti. Ricarica la pagina tra poco.";
    errore.hidden = false;
    return;
  }
  disegnaIndice(dati);
  disegnaUnitaPerCategoria(dati);
  mostraTornaIndietro();
  vaiAllUnitaRichiesta();
}

window.addEventListener("hashchange", vaiAllUnitaRichiesta);
caricaImpara();
