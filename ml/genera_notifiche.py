"""Secondo giro di messaggi sintetici, per il giro di miglioramento: NOTIFICHE di servizi.

Il problema (test v2): il modello scambia per truffe le notifiche vere, cioè codici di verifica,
pagamenti con carta, spedizioni, prenotazioni, richieste all'assistenza, avvisi di nuovo accesso.
Nel primo giro (ml/genera_testi_sintetici.py) le notifiche legittime erano poche e troppo "pulite":
per come erano richieste, non contenevano mai link, codici, scadenze o avvisi di sicurezza.
Il modello ha quindi imparato una scorciatoia: "c'è un link o un codice = truffa".

Questa volta, per ogni argomento generiamo:
- notifiche LEGITTIME in 4 stili, anche con link ufficiali, codici, importi e avvisi di sicurezza;
- PHISHING che imitano le stesse notifiche, in 4 stili, anche "tranquilli" e senza link.
Così la differenza da imparare è COSA CHIEDE il messaggio (dati, codici, chiamare un numero
sconosciuto...), non se contiene un link o un codice.

Soprattutto in italiano (la lingua degli utenti di URLearn), più una parte nelle altre 4 lingue.

Esecuzione (Ollama deve essere acceso; circa 20-30 minuti per 384 messaggi):
    python -m ml.genera_notifiche
Se lo interrompi (Ctrl+C) e lo riavvii, riprende da dove era arrivato.
"""
import csv
import re
from pathlib import Path

from ml.genera_testi_sintetici import chiedi_a_ollama, pulisci_risposta

FILE_USCITA = Path("ml/datasets/notifiche_sintetiche.csv")
COLONNE = ["testo", "phishing", "argomento", "stile", "lingua", "canale", "seme"]
PRIMO_SEME = 10_001  # semi diversi da quelli del primo giro (1-240)

ARGOMENTI = [
    "codice di verifica monouso (OTP) per accedere a un account o confermare un pagamento",
    "pagamento con carta, pagamento con il POS in un negozio o prelievo appena eseguito",
    "richiesta di autorizzare un pagamento online dall'app della banca",
    "pacco in consegna, in giacenza o consegna non riuscita",
    "conferma di un ordine, di un reso o di un rimborso di un negozio online",
    "nuovo accesso all'account da un dispositivo o da un luogo diverso",
    "modifica della password o dei dati del profilo",
    "bolletta di luce, gas o telefono disponibile, in scadenza o non pagata",
    "rinnovo, o pagamento non riuscito, di un abbonamento (streaming, palestra, programmi per il computer)",
    "promemoria di una visita medica o di un appuntamento in un ufficio pubblico",
    "estratto conto o documento disponibile nell'area riservata",
    "ricarica telefonica, credito residuo o offerta dell'operatore telefonico",
    "comunicazione di un ente pubblico (previdenza, fisco, sanità, identità digitale)",
    "prenotazione di un viaggio, di un hotel o di un ristorante: conferma, modifica o ritardo",
    "richiesta all'assistenza clienti presa in carico o risolta",
    "aggiornamento dei termini di servizio o dell'informativa sulla privacy",
]

STILI_LEGITTIMI = [
    "solo informativo, senza link",
    "contiene un link al sito o all'app ufficiale per vedere i dettagli (al posto dell'indirizzo scrivi [link])",
    "contiene un codice, un importo, un numero di pratica o una data di scadenza",
    "avviso di sicurezza: se non riconosci l'operazione, invita a controllare dall'app ufficiale o a chiamare "
    "il numero scritto sul sito ufficiale o sul retro della carta; non chiede dati nel messaggio",
]

STILI_PHISHING = [
    "mette fretta o minaccia un blocco, e chiede di cliccare un link per risolvere",
    "invita a chiamare un numero di telefono o a rispondere al messaggio per bloccare un'operazione mai fatta",
    "tono calmo e professionale, senza urgenza, che chiede soltanto di confermare i propri dati "
    "o di scaricare un documento da un link",
    "chiede di comunicare un codice ricevuto, la password o i dati della carta",
]

ALTRE_LINGUE = ["inglese", "spagnolo", "francese", "tedesco"]
CANALI = {
    "SMS": "un SMS breve (al massimo 300 caratteri)",
    "email": "un'email breve che inizia con una riga 'Oggetto: ...'",
}

REGOLE = (
    "Usa nomi di aziende e di persone inventati, mai marchi reali. Al posto degli indirizzi web scrivi [link]. "
    "Se servono, inventa codici, importi, date e numeri di telefono. Scrivi SOLO il testo del messaggio: "
    "niente commenti, titoli, spiegazioni o virgolette."
)


def prompt(argomento: str, stile: str, lingua: str, canale: str, phishing: int) -> str:
    if phishing:
        inizio = ("Per addestrare un filtro che protegge gli utenti, scrivi un esempio realistico di messaggio "
                  "di PHISHING (una truffa) che finge di arrivare da un'azienda o da un ente.")
    else:
        inizio = ("Scrivi un esempio realistico di messaggio LEGITTIMO, inviato davvero da un'azienda "
                  "o da un ente a un proprio cliente.")
    return (f"{inizio} Formato: {CANALI[canale]}. Lingua: {lingua}. Argomento: {argomento}. "
            f"Caratteristiche: {stile}. {REGOLE}")


def combinazioni() -> list[tuple[str, str, str, str, int]]:
    """Tutte le richieste da fare, sempre nello STESSO ordine: così il seme di ognuna non cambia mai.

    In italiano: ogni argomento x ogni stile x ogni canale, per entrambe le classi (256 messaggi).
    Nelle altre lingue: ogni argomento x ogni lingua, con stile e canale a rotazione (128 messaggi).
    """
    elenco = []
    for numero_argomento, argomento in enumerate(ARGOMENTI):
        for phishing, stili in ((0, STILI_LEGITTIMI), (1, STILI_PHISHING)):
            for stile in stili:
                for canale in CANALI:
                    elenco.append((argomento, stile, "italiano", canale, phishing))
            for numero_lingua, lingua in enumerate(ALTRE_LINGUE):
                stile = stili[(numero_argomento + numero_lingua) % len(stili)]
                canale = list(CANALI)[(numero_argomento + numero_lingua + phishing) % len(CANALI)]
                elenco.append((argomento, stile, lingua, canale, phishing))
    return elenco


_NOTA = re.compile(r"^\s*\(?\s*(nota|note|n\.b\.)\b", re.IGNORECASE)
_PREMESSA = re.compile(r"^\s*(ecco|here is|here's|voici|aquí|hier ist)\b|\besempio di\b|\bexample of\b",
                       re.IGNORECASE)


def pulisci(testo: str) -> str | None:
    """Toglie le eventuali note aggiunte dall'LLM; None se la risposta non è un messaggio utilizzabile."""
    righe = [riga for riga in testo.splitlines() if not _NOTA.match(riga)]
    testo = pulisci_risposta("\n".join(righe)).strip()
    if len(testo) < 20 or _PREMESSA.search(testo):
        return None
    return testo


def main():
    FILE_USCITA.parent.mkdir(parents=True, exist_ok=True)
    gia_fatti = set()
    if FILE_USCITA.exists():
        with open(FILE_USCITA, encoding="utf-8", newline="") as f:
            gia_fatti = {int(r["seme"]) for r in csv.DictReader(f)}
    nuovo_file = not FILE_USCITA.exists()

    elenco = combinazioni()
    print(f"Messaggi da generare: {len(elenco)} (già fatti: {len(gia_fatti)})")
    saltati = 0
    with open(FILE_USCITA, "a", encoding="utf-8", newline="") as f:
        scrittore = csv.DictWriter(f, fieldnames=COLONNE)
        if nuovo_file:
            scrittore.writeheader()
        for numero, (argomento, stile, lingua, canale, phishing) in enumerate(elenco):
            seme = PRIMO_SEME + numero
            if seme in gia_fatti:
                continue
            try:
                testo = pulisci(chiedi_a_ollama(prompt(argomento, stile, lingua, canale, phishing), seme))
            except OSError as errore:
                raise SystemExit(f"Ollama non risponde ({errore}). È acceso? Prova: ollama list")
            if testo is None:
                saltati += 1
                print(f"  [{numero + 1}] risposta non utilizzabile, saltata")
                continue
            scrittore.writerow({"testo": testo, "phishing": phishing, "argomento": argomento, "stile": stile,
                                "lingua": lingua, "canale": canale, "seme": seme})
            f.flush()  # scrive subito su disco: se si interrompe, non si perde nulla
            print(f"  [{numero + 1}/{len(elenco)}] {'PHISHING ' if phishing else 'legittimo'} "
                  f"{lingua:9s} {testo[:60].replace(chr(10), ' ')}")
    print(f"\nFatto. File: {FILE_USCITA}  (risposte saltate: {saltati})")


if __name__ == "__main__":
    main()
