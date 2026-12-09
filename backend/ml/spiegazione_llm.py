"""Spiegazione in linguaggio naturale scritta dall'LLM locale (Qwen, tramite Ollama).

COME GARANTIAMO CHE L'LLM NON INVENTI (RF-09):
  1. L'LLM non vede il messaggio: riceve solo un elenco di FATTI numerati (F0, F1...) presi
     dall'analisi già fatta, più alcuni CONSIGLI (C1, C2...).
  2. Per ogni frase deve dire su quali fatti si basa.
  3. Un controllore automatico verifica ogni frase (verifica_frase): niente numeri, nomi,
     indirizzi o citazioni che non siano nei fatti; niente contraddizioni con il verdetto;
     la frase deve "parlare" dei fatti che cita. Le frasi che non passano vengono SCARTATE.
  4. Se non resta nessuna frase valida si riprova una volta; poi si usa un testo prefissato (RNF-18).

TEMPI (RNF-02): tutto deve concludersi entro TEMPO_MASSIMO secondi; poi si passa al testo prefissato.
"""
import json
import os
import re
import threading
import time
import urllib.request

INDIRIZZO_OLLAMA = os.getenv("URLEARN_OLLAMA_URL", "http://localhost:11434")
MODELLO_LLM = os.getenv("URLEARN_LLM_MODELLO", "qwen2.5:7b")
TEMPO_MASSIMO = float(os.getenv("URLEARN_LLM_TIMEOUT", "8"))   # secondi (RNF-02 chiede entro 10)
TEMPO_MINIMO_PER_RIPROVARE = 4.0
FRASI_MASSIME = 4
FATTI_MASSIMI = 12

# Quante richieste all'LLM possono essere in corso INSIEME: le altre aspettano il loro turno
# (se l'attesa supera il tempo massimo, si usa il testo prefissato).
_POSTI_LLM = threading.BoundedSemaphore(int(os.getenv("URLEARN_LLM_CONTEMPORANEI", "2")))

FONTE_LLM = "assistente IA"
FONTE_RISERVA = "testo automatico"

APERTURE = {
    "Pericoloso": "L'analisi indica che questo contenuto è molto probabilmente una truffa (phishing)",
    "Sospetto": "L'analisi indica che questo contenuto potrebbe essere una truffa (phishing)",
    "Sicuro": "L'analisi non ha trovato segnali tipici delle truffe (phishing)",
}

CONSIGLI = {
    "a_rischio": [
        "Non cliccare sui link del messaggio e non rispondere.",
        "Se hai dubbi, contatta l'azienda o l'ente usando i recapiti ufficiali (il loro sito o la loro app), "
        "non quelli scritti nel messaggio.",
        "Non inserire mai password, codici o dati della carta in una pagina aperta da un link ricevuto.",
    ],
    "sicuro": [
        "Resta comunque prudente: se un messaggio ti chiede dati o pagamenti, verifica sempre tramite i canali ufficiali.",
    ],
}

ISTRUZIONI = """Sei l'assistente di URLearn, un'applicazione che aiuta persone non esperte a riconoscere le truffe online (phishing).
Devi spiegare il risultato di un'analisi GIÀ FATTA: non rifare l'analisi e non cambiare il verdetto.

Regole obbligatorie:
1. Usa SOLO le informazioni scritte nei FATTI. Non aggiungere motivi, nomi, numeri, indirizzi o dettagli che non ci sono.
2. Scrivi in italiano semplice, con frasi brevi, dando del tu al lettore. Evita i termini tecnici: se un fatto è tecnico, spiegalo con parole comuni.
3. Scrivi da 2 a 4 frasi di spiegazione, partendo dai fatti più importanti. Poi scrivi 1 frase di consiglio, scelta tra i CONSIGLI.
4. Per ogni frase indica in "fatti" gli identificativi dei fatti su cui si basa (es. ["F2"]). Per la frase di consiglio indica il consiglio usato (es. ["C1"]).
5. Rispondi SOLO con un oggetto JSON in questo formato:
{"frasi": [{"testo": "prima frase", "fatti": ["F0"]}, {"testo": "...", "fatti": ["F1", "F2"]}, {"testo": "frase di consiglio", "fatti": ["C1"]}]}"""


# ------------------------------------------------------------------ 1. I fatti

def _minuscola_iniziale(testo: str) -> str:
    return testo[:1].lower() + testo[1:]


def _pezzi_evidenziati(segmenti: list[dict]) -> dict:
    """Per ogni descrizione, i pezzi di testo evidenziati (es. 'Compare il nome di un marchio...' -> ['poste'])."""
    pezzi = {}
    for segmento in segmenti:
        for descrizione in segmento["descrizioni"]:
            elenco = pezzi.setdefault(descrizione, [])
            if segmento["testo"].strip() and segmento["testo"] not in elenco:
                elenco.append(segmento["testo"])
    return pezzi


def costruisci_fatti(esito: dict) -> tuple[list[dict], list[dict]]:
    """Trasforma il risultato dell'analisi in un elenco di fatti numerati e di consigli."""
    verdetto, punteggio = esito["verdetto"], esito["punteggio"]
    spiegazione = esito.get("spiegazione") or {"url": [], "testo": None, "bonus_concordanza": False}
    fatti = [f"{APERTURE[verdetto]}: verdetto «{verdetto}», con un rischio di {punteggio} su 100."]

    for scheda in spiegazione["url"]:
        chi = "Il link che hai inserito" if scheda["origine"] == "indirizzo inserito" else "Un link contenuto nel messaggio"
        fatti.append(f"{chi} è {scheda['indirizzo']} e ha un rischio di {scheda['punteggio']} su 100.")
        pezzi = _pezzi_evidenziati(scheda["segmenti"])
        for segnale in esito["segnali"]:
            if segnale.get("origine") == scheda["origine"] and segnale["punti"] > 0:
                dove = pezzi.get(segnale["descrizione"])
                dettaglio = f" (nell'indirizzo: {', '.join('«' + p + '»' for p in dove)})" if dove else ""
                fatti.append(f"Nel link: {_minuscola_iniziale(segnale['descrizione'])}{dettaglio}.")
        if verdetto == "Sicuro":
            if scheda["punteggio_modello"] < 40:
                fatti.append("Secondo il modello di IA, il nome del sito non ha caratteristiche tipiche dei siti truffa.")
        else:
            scelti = [f for f in scheda["fattori_modello"]
                      if f["effetto"] == "aumenta il rischio" and f["forza"] != "debole"]
            for fattore in scelti[:2]:
                # per le caratteristiche sì/no il valore è sottinteso ("sì"); per i numeri lo mostriamo
                valore = "" if fattore["valore"] in ("sì", "no") else f" ({fattore['valore']})"
                fatti.append("Secondo il modello di IA, il nome del sito ha una caratteristica tipica dei siti truffa: "
                             f"{_minuscola_iniziale(fattore['descrizione'])}{valore}.")

    testo = spiegazione.get("testo")
    if testo:
        if testo["punteggio_modello"] >= 40:
            fatti.append("Secondo il modello di IA, il contenuto del messaggio somiglia a quello di messaggi truffa noti.")
        for segnale in esito["segnali"]:
            if segnale.get("origine") == "testo" and segnale["punti"] > 0:
                fatti.append(f"Nel testo: {_minuscola_iniziale(segnale['descrizione'])}.")
        for frase in testo["frasi"][:2]:
            fatti.append(f"Secondo il modello di IA, la frase «{frase['testo'][:150].strip()}» è quella che più "
                         "fa pensare a una truffa.")
    if spiegazione.get("bonus_concordanza"):
        fatti.append("Sia il link sia il testo del messaggio sono sospetti, e questo rafforza il verdetto.")
    if len(fatti) == 1 + len(spiegazione["url"]) and verdetto == "Sicuro":
        fatti.append("Non sono stati trovati segnali di allarme.")

    fatti = fatti[:FATTI_MASSIMI]
    consigli = CONSIGLI["sicuro" if verdetto == "Sicuro" else "a_rischio"]
    return ([{"id": f"F{i}", "testo": t} for i, t in enumerate(fatti)],
            [{"id": f"C{i + 1}", "testo": t} for i, t in enumerate(consigli)])


def prepara_messaggi(fatti: list[dict], consigli: list[dict]) -> list[dict]:
    elenco_fatti = "\n".join(f"{f['id']}: {f['testo']}" for f in fatti)
    elenco_consigli = "\n".join(f"{c['id']}: {c['testo']}" for c in consigli)
    return [
        {"role": "system", "content": ISTRUZIONI},
        {"role": "user", "content": f"FATTI:\n{elenco_fatti}\n\nCONSIGLI:\n{elenco_consigli}"},
    ]


# ------------------------------------------------------------------ 2. La chiamata all'LLM

def chiedi_a_ollama(messaggi: list[dict], tempo_massimo: float) -> str:
    corpo = json.dumps({
        "model": MODELLO_LLM, "messages": messaggi, "stream": False, "format": "json",
        "keep_alive": "30m",  # tiene il modello caricato in memoria per 30 minuti: le risposte successive sono più rapide
        "options": {"temperature": 0.2, "seed": 42, "num_predict": 400},
    }).encode("utf-8")
    richiesta = urllib.request.Request(f"{INDIRIZZO_OLLAMA}/api/chat", data=corpo,
                                       headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(richiesta, timeout=tempo_massimo) as risposta:
        return json.loads(risposta.read())["message"]["content"]


def riscalda_llm() -> None:
    """All'avvio del server carichiamo il modello nella scheda video, così la prima spiegazione è veloce."""
    try:
        chiedi_a_ollama([{"role": "user", "content": "Rispondi solo: {}"}], tempo_massimo=120)
        print(f"Assistente IA pronto ({MODELLO_LLM}).")
    except Exception as errore:  # noqa: BLE001 - non deve mai bloccare il server
        print(f"ATTENZIONE: assistente IA non disponibile ({errore}). Si useranno le spiegazioni automatiche.")


def leggi_risposta(grezza: str) -> list[dict]:
    """Dal JSON dell'LLM all'elenco [{testo, fatti}]. Tollera piccole imprecisioni di formato."""
    try:
        dati = json.loads(grezza)
    except (json.JSONDecodeError, TypeError):
        return []
    frasi = dati.get("frasi") if isinstance(dati, dict) else None
    if not isinstance(frasi, list):
        return []
    risultato = []
    for frase in frasi:
        if not isinstance(frase, dict) or not isinstance(frase.get("testo"), str):
            continue
        fatti = frase.get("fatti", [])
        if isinstance(fatti, str):
            fatti = re.split(r"[,\s]+", fatti)
        testo = frase["testo"]
        fatti = list(fatti) + re.findall(r"\[([FC]\d+)\]", testo)  # identificativi scritti dentro il testo
        testo = re.sub(r"\s*\[[FC]\d+\]", "", testo).strip()
        identificativi = [str(f).strip("[] ").upper() for f in fatti if str(f).strip("[] ")]
        risultato.append({"testo": testo, "fatti": list(dict.fromkeys(identificativi))})
    return risultato


# ------------------------------------------------------------------ 3. Il controllore

_PAROLE_VUOTE = {
    "questo", "questa", "questi", "queste", "quello", "quella", "perché", "anche", "della", "delle", "degli",
    "dello", "nella", "nelle", "negli", "sono", "molto", "messaggio", "messaggi", "testo", "link", "sito",
    "siti", "analisi", "potrebbe", "essere", "hanno", "infatti", "inoltre", "quindi", "però", "tuttavia",
    "secondo", "modello", "intelligenza", "artificiale", "contenuto", "stato", "stata", "viene", "fatto",
}
_PAROLE_SEMPRE_AMMESSE = {"ia", "urlearn", "https", "http", "sms", "email", "phishing", "internet", "consiglio"}
_RASSICURANTE = re.compile(
    r"(?<!non )\b(?:è|sembra|risulta|appare)\s+(?:del tutto\s+|completamente\s+)?"
    r"(?:sicur[oa]|affidabile|legittim[oa]|innocu[oa]|attendibile)\b"
    r"|\bpuoi\s+(?:stare\s+tranquill[oa]|fidarti)\b|\bnon\s+è\s+(?:pericolos[oa]|una\s+truffa|sospett[oa])\b",
    re.IGNORECASE,
)
_ALLARMANTE = re.compile(r"(?<!non )\b(?:è|sembra|risulta)\s+(?:sicuramente\s+)?(?:una\s+truffa|pericolos[oa])\b",
                         re.IGNORECASE)


def _radici(testo: str) -> set[str]:
    """Le 'radici' (prime 5 lettere) delle parole importanti: 'sospeso' e 'sospensione' -> 'sospe'."""
    parole = re.findall(r"[a-zà-ÿ]{5,}", testo.lower())
    return {p[:5] for p in parole if p not in _PAROLE_VUOTE}


def verifica_frase(frase: dict, fatti_per_id: dict, verdetto: str) -> str | None:
    """Restituisce None se la frase è accettabile, altrimenti il MOTIVO per cui va scartata."""
    testo = frase["testo"]
    if not testo or len(testo) > 350:
        return "frase vuota o troppo lunga"
    if not frase["fatti"]:
        return "non indica su quali fatti si basa"
    sconosciuti = [i for i in frase["fatti"] if i not in fatti_per_id]
    if sconosciuti:
        return f"cita fatti inesistenti: {', '.join(sconosciuti)}"

    tutti_i_fatti = " ".join(fatti_per_id.values()).lower()
    citati = " ".join(fatti_per_id[i] for i in frase["fatti"]).lower() + " " + fatti_per_id.get("F0", "").lower()

    for numero in re.findall(r"\d+(?:[.,]\d+)?", testo):
        if numero not in citati:
            return f"contiene un numero non presente nei fatti citati: {numero}"
    for citazione in re.findall(r"«([^»]+)»|\"([^\"]+)\"", testo):
        pezzo = (citazione[0] or citazione[1]).strip().lower()
        if pezzo and pezzo not in tutti_i_fatti:
            return f"cita parole non presenti nei fatti: «{pezzo}»"
    for indirizzo in re.findall(r"\b(?:https?://)?[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}(?:/\S*)?", testo.lower()):
        if indirizzo.rstrip(".,;:!?)") not in tutti_i_fatti:
            return f"nomina un indirizzo non presente nei fatti: {indirizzo}"
    for parola in re.finditer(r"\b[A-ZÀ-Ý][A-Za-zÀ-ÿ']{2,}", testo):
        precedente = testo[: parola.start()].rstrip()
        inizio_frase = not precedente or precedente[-1] in ".!?:«\"("
        if not inizio_frase and parola.group().lower() not in tutti_i_fatti \
                and parola.group().lower() not in _PAROLE_SEMPRE_AMMESSE:
            return f"nomina qualcosa che non è nei fatti: {parola.group()}"

    if verdetto != "Sicuro" and _RASSICURANTE.search(testo):
        return "rassicura il lettore, ma il verdetto non è «Sicuro»"
    if verdetto == "Sicuro" and _ALLARMANTE.search(testo):
        return "allarma il lettore, ma il verdetto è «Sicuro»"

    radici_frase = _radici(testo)
    if len(radici_frase) >= 3 and not radici_frase & _radici(citati):
        return "non parla dei fatti che cita"
    return None


# ------------------------------------------------------------------ 4. Il risultato finale

def spiegazione_di_riserva(esito: dict, fatti: list[dict], consigli: list[dict]) -> dict:
    """Testo prefissato, usato quando l'LLM non è disponibile o non ha prodotto frasi valide (RNF-18).

    È volutamente breve: il verdetto, il segnale più importante e un rimando alle parti evidenziate.
    """
    frasi = [f"{APERTURE[esito['verdetto']]}, con un rischio di {esito['punteggio']} su 100."]
    segnali = sorted((s for s in esito["segnali"] if s["punti"] > 0), key=lambda s: s["punti"], reverse=True)
    if segnali and esito["verdetto"] != "Sicuro":
        frasi.append(f"Il segnale più importante: {_minuscola_iniziale(segnali[0]['descrizione'].rstrip('.'))}.")
    frasi.append("Trovi tutti i dettagli nelle parti evidenziate qui sotto.")
    consiglio = consigli[1]["testo"] if len(consigli) > 1 else consigli[0]["testo"]
    return {"fonte": FONTE_RISERVA, "frasi": frasi, "consiglio": consiglio}


def genera_spiegazione(esito: dict, chiedi=None, tempo_massimo: float | None = None) -> dict:
    """Prova a ottenere una spiegazione VERIFICATA dall'LLM; altrimenti usa il testo prefissato.

    Non solleva mai eccezioni: nel peggiore dei casi restituisce la spiegazione di riserva.
    `chiedi` serve ai test, per sostituire Ollama con una funzione finta.
    """
    chiedi = chiedi or chiedi_a_ollama
    inizio = time.monotonic()
    scadenza = inizio + (tempo_massimo or TEMPO_MASSIMO)
    fatti, consigli = costruisci_fatti(esito)
    fatti_per_id = {f["id"]: f["testo"] for f in fatti + consigli}
    messaggi = prepara_messaggi(fatti, consigli)
    tentativi, proposte_totali, valide_totali = [], 0, 0
    risultato = None

    for numero in range(2):  # al massimo 2 tentativi
        rimasto = scadenza - time.monotonic()
        if rimasto < (1.0 if numero == 0 else TEMPO_MINIMO_PER_RIPROVARE):
            break  # non c'è abbastanza tempo per (ri)provare

        # Aspettiamo il nostro turno: al massimo N richieste all'LLM nello stesso momento
        if not _POSTI_LLM.acquire(timeout=max(rimasto - 0.5, 0.05)):
            tentativi.append({"errore": "assistente occupato da altre richieste"})
            break
        try:
            grezza = chiedi(messaggi, max(scadenza - time.monotonic(), 0.5))
        except Exception as errore:  # noqa: BLE001 - qualsiasi problema -> testo di riserva
            tentativi.append({"errore": f"{type(errore).__name__}: {errore}"[:200]})
            break
        finally:
            _POSTI_LLM.release()  # liberiamo il posto in ogni caso

        # Controlliamo ogni frase proposta
        proposte = leggi_risposta(grezza)
        valide, scartate = [], []
        for frase in proposte:
            motivo = verifica_frase(frase, fatti_per_id, esito["verdetto"])
            if motivo is None:
                valide.append(frase)
            else:
                scartate.append({"testo": frase["testo"], "motivo": motivo})
        proposte_totali += len(proposte)
        valide_totali += len(valide)
        tentativi.append({"proposte": len(proposte), "valide": len(valide), "scartate": scartate})

        spiegazione = [f["testo"] for f in valide if any(i.startswith("F") for i in f["fatti"])][:FRASI_MASSIME]
        if spiegazione:  # almeno una frase valida basata sui fatti: va bene così
            # Per il consiglio mostriamo il TESTO ESATTO del consiglio scelto dall'LLM (scritto da noi,
            # quindi sempre corretto e adatto al verdetto), non una sua riformulazione.
            scelto = next((f["fatti"][0] for f in valide if all(i.startswith("C") for i in f["fatti"])), "C1")
            consiglio = fatti_per_id.get(scelto, consigli[0]["testo"])
            risultato = {"fonte": FONTE_LLM, "frasi": spiegazione, "consiglio": consiglio}
            break

    if risultato is None:
        risultato = spiegazione_di_riserva(esito, fatti, consigli)

    return {
        **risultato,
        "frasi_scartate": proposte_totali - valide_totali,
        # FEDELTÀ (RNF-06): quota di frasi proposte dall'LLM che hanno superato il controllo
        "fedelta": round(valide_totali / proposte_totali, 3) if proposte_totali else None,
        "tentativi": tentativi,
        "fatti": fatti,
        "secondi": round(time.monotonic() - inizio, 2),
    }
