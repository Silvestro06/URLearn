// L'indice di Impara (impara.html): quattro riquadri grandi, uno per area, letti da data/impara.json (RF-16).
// Usa le funzioni di comune.js.

function creaRiquadro(area, lezioni) {
  const quante = lezioni.filter((lezione) => lezione.categoria === area.id).length;
  const titolo = crea("h2", "titolone", area.titolo);
  titolo.id = `titolo-${area.id}`;
  const riquadro = crea("section", `riquadro area-${area.colore}`, titolo,
    crea("div", "riquadro-testo", crea("p", "", area.breve),
      // Tutto il riquadro si può premere, ma il collegamento vero è uno solo
      creaCollegamento("bottone bottone-grande", `area.html?area=${area.id}`,
        `Apri le ${quante} lezioni`, crea("span", "solo-voce", `: ${area.titolo}`))),
    creaImmagine(area.immagine, "", "riquadro-disegno"));
  riquadro.setAttribute("aria-labelledby", titolo.id);
  return riquadro;
}

async function caricaIndice() {
  const { ok, dati } = await chiediAlServer(LEZIONI);
  if (!ok) {
    const errore = document.getElementById("messaggio-errore");
    errore.textContent = "Non riesco a caricare le lezioni. Ricarica la pagina tra poco.";
    errore.hidden = false;
    return;
  }
  document.getElementById("indice").replaceChildren(...dati.categorie.map((area) => creaRiquadro(area, dati.unita)));
}

// Nelle versioni precedenti le lezioni erano tutte qui (impara.html#urgenza): un vecchio
// collegamento porta comunque alla lezione giusta.
async function seguiVecchioCollegamento() {
  const id = window.location.hash.slice(1);
  if (!id) return;
  const { ok, dati } = await chiediAlServer(LEZIONI);
  const lezione = ok ? dati.unita.find((unita) => unita.id === id) : null;
  if (lezione) window.location.replace(`area.html?area=${lezione.categoria}#${lezione.id}`);
}

caricaIndice();
seguiVecchioCollegamento();
