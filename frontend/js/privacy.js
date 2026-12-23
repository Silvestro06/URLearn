// Pagina "I tuoi dati" (privacy.html): l'esempio prima/dopo e la cancellazione di tutti i dati (RF-15, RNF-16).
// Usa le funzioni di comune.js.

// ---------- Che cosa resta salvato? ----------
// Ogni coppia è [quello che scrivi, quello che salviamo]: sono le stesse sostituzioni che fa il server
// (backend/ml/mascheramento.py). Il test tests/test_pagine.py controlla che coincidano davvero.
const ESEMPIO = [
  "Ciao ", ["Marco", "[NOME]"], ", il tuo ordine è pronto. Chiama il ", ["333 1234567", "[TELEFONO]"],
  " o scrivi a ", ["marco.rossi@esempio.it", "[EMAIL]"], ". Codice: ", ["482915", "[CODICE]"],
];
const pulsanti = [document.getElementById("mostra-prima"), document.getElementById("mostra-dopo")];

function mostraVersione(quale) { // 0 = quello che scrivi, 1 = quello che salviamo
  pulsanti.forEach((pulsante, posizione) => pulsante.setAttribute("aria-pressed", String(posizione === quale)));
  document.getElementById("messaggio-esempio").replaceChildren(...ESEMPIO.map((pezzo) => (
    typeof pezzo === "string" ? pezzo : crea("mark", quale === 1 ? "coperto" : "", pezzo[quale]))));
}
pulsanti.forEach((pulsante, posizione) => pulsante.addEventListener("click", () => mostraVersione(posizione)));
mostraVersione(0);

// ---------- Cancellare tutto ----------
document.getElementById("cancella-tutto").addEventListener("click", async () => {
  const conferma = await chiediConferma("Eliminare tutti i tuoi dati?",
    "Cancelliamo tutte le analisi fatte da questo browser. L'operazione non si può annullare.", "Elimina tutto");
  if (!conferma) return;
  const { ok, dati } = await chiediAlServer("/api/history", { method: "DELETE" });
  const esito = document.getElementById("esito-cancellazione");
  if (!ok) { esito.textContent = dati.errore; return; }
  if (dati.eliminate === 0) esito.textContent = "Non c'era niente da cancellare: non abbiamo tue analisi.";
  else esito.textContent = dati.eliminate === 1 ? "Fatto: 1 analisi cancellata." : `Fatto: ${dati.eliminate} analisi cancellate.`;
});
