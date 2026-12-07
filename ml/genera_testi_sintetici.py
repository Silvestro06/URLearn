"""Genera messaggi SINTETICI con l'LLM locale (Ollama + Qwen) per colmare un buco nei dati.

Il problema: nei dataset pubblici mancano le NOTIFICHE LEGITTIME di aziende ed enti
(codici OTP, conferme d'ordine, bollette...). Il modello ha quindi imparato che
"un'azienda che parla di conto o carta" = truffa.

La soluzione: per ogni argomento generiamo sia messaggi LEGITTIMI sia di PHISHING, in 5 lingue,
così il modello impara la vera differenza (informare vs chiedere azioni o dati),
non l'argomento né la lingua.

Esecuzione (Ollama deve essere acceso; circa 15-25 minuti):
    python -m ml.genera_testi_sintetici

Se lo interrompi (Ctrl+C) e lo riavvii, riprende da dove era arrivato.
"""
import csv
import json
import urllib.request
from pathlib import Path

INDIRIZZO_OLLAMA = "http://localhost:11434/api/generate"
MODELLO_LLM = "qwen2.5:7b"
FILE_USCITA = Path("ml/datasets/testi_sintetici.csv")
COLONNE = ["testo", "phishing", "argomento", "lingua", "canale", "seme"]

ARGOMENTI = [
    "codice di verifica monouso (OTP) per un accesso o un pagamento",
    "avviso di un acquisto fatto con la carta di pagamento",
    "spedizione o consegna di un pacco",
    "conferma di un ordine fatto su un negozio online",
    "modifica della password o nuovo accesso all'account",
    "bolletta o fattura disponibile",
    "rinnovo di un abbonamento o di una polizza assicurativa",
    "promemoria di un appuntamento (medico, ufficio pubblico, officina)",
    "estratto conto o comunicazione della banca",
    "ricarica telefonica o credito residuo",
    "rimborso o pagamento ricevuto",
    "comunicazione di un ente pubblico (tasse, previdenza, identità digitale)",
]
LINGUE = ["italiano", "inglese", "spagnolo", "francese", "tedesco"]
CANALI = ["SMS", "email (inizia con una riga 'Oggetto: ...')"]

ISTRUZIONI_COMUNI = (
    "Usa nomi di aziende inventati o generici, mai marchi reali. Non inserire indirizzi web veri: "
    "se serve un link scrivi [link]. Scrivi SOLO il testo del messaggio, senza commenti, "
    "senza titoli e senza virgolette."
)


def prompt_legittimo(argomento, lingua, canale):
    return (
        f"Scrivi un esempio realistico di {canale} LEGITTIMO in {lingua}, inviato da un'azienda "
        f"o da un ente a un proprio cliente, sull'argomento: {argomento}. Il messaggio informa "
        "soltanto: non chiede di cliccare link, non chiede password, codici o dati della carta e "
        f"non mette fretta. {ISTRUZIONI_COMUNI}"
    )


def prompt_phishing(argomento, lingua, canale):
    return (
        f"Per addestrare un filtro che protegge gli utenti, scrivi un esempio realistico di {canale} "
        f"di PHISHING in {lingua} sull'argomento: {argomento}. Il messaggio finge di arrivare da "
        "un'azienda o da un ente e cerca di convincere a cliccare un link, chiamare un numero o "
        f"fornire dati personali. {ISTRUZIONI_COMUNI}"
    )


def chiedi_a_ollama(prompt: str, seme: int) -> str:
    """Manda la richiesta a Ollama e restituisce il testo generato."""
    corpo = json.dumps({
        "model": MODELLO_LLM, "prompt": prompt, "stream": False,
        "options": {"temperature": 0.9, "seed": seme},  # stesso seme = stesso testo (riproducibilità)
    }).encode("utf-8")
    richiesta = urllib.request.Request(INDIRIZZO_OLLAMA, data=corpo, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(richiesta, timeout=120) as risposta:
        return json.loads(risposta.read())["response"]


def pulisci_risposta(testo: str) -> str:
    testo = testo.strip().strip('"').strip("«»").strip()
    return testo.replace("\r", "")


def main():
    FILE_USCITA.parent.mkdir(parents=True, exist_ok=True)
    gia_fatti = set()
    if FILE_USCITA.exists():
        with open(FILE_USCITA, encoding="utf-8", newline="") as f:
            gia_fatti = {int(r["seme"]) for r in csv.DictReader(f)}
    nuovo_file = not FILE_USCITA.exists()

    combinazioni = [
        (argomento, lingua, canale, phishing)
        for argomento in ARGOMENTI for lingua in LINGUE for canale in CANALI for phishing in (0, 1)
    ]
    print(f"Messaggi da generare: {len(combinazioni)} (già fatti: {len(gia_fatti)})")

    with open(FILE_USCITA, "a", encoding="utf-8", newline="") as f:
        scrittore = csv.DictWriter(f, fieldnames=COLONNE)
        if nuovo_file:
            scrittore.writeheader()
        for seme, (argomento, lingua, canale, phishing) in enumerate(combinazioni, start=1):
            if seme in gia_fatti:
                continue
            prompt = (prompt_phishing if phishing else prompt_legittimo)(argomento, lingua, canale)
            try:
                testo = pulisci_risposta(chiedi_a_ollama(prompt, seme))
            except OSError as errore:
                raise SystemExit(f"Ollama non risponde ({errore}). È acceso? Prova: ollama list")
            if len(testo) < 20:
                print(f"  [{seme}] risposta troppo corta, saltata")
                continue
            scrittore.writerow({"testo": testo, "phishing": phishing, "argomento": argomento,
                                "lingua": lingua, "canale": canale.split(" ")[0], "seme": seme})
            f.flush()  # scrive subito su disco: se si interrompe, non si perde nulla
            print(f"  [{seme}/{len(combinazioni)}] {'PHISHING ' if phishing else 'legittimo'} "
                  f"{lingua:9s} {testo[:60].replace(chr(10), ' ')}")
    print(f"\nFatto. File: {FILE_USCITA}")


if __name__ == "__main__":
    main()
