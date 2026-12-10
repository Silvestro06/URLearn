"""Spiegazione in linguaggio naturale scritta dall'LLM locale (Qwen, tramite Ollama).

COME GARANTIAMO CHE L'LLM NON INVENTI (RF-09):
  1. L'LLM non vede il messaggio: riceve solo un elenco di FATTI numerati (F0, F1...) presi
     dall'analisi già fatta, in ordine di importanza, più alcuni CONSIGLI (C1, C2...).
  2. Deve rispondere seguendo uno SCHEMA JSON obbligatorio: per ogni frase indica su quali fatti
     si basa (può scegliere solo tra quelli esistenti) e sceglie un consiglio tra quelli dati.
  3. Un controllore automatico verifica ogni frase (verifica_frase): niente numeri, nomi,
     indirizzi o citazioni che non siano nei fatti; niente contraddizioni con il verdetto;
     la frase deve "parlare" dei fatti che cita. Le frasi che non passano vengono SCARTATE.
  4. Se non resta nessuna frase valida si riprova una volta; poi si usa un testo prefissato (RNF-18).
  5. Il consiglio mostrato è sempre il testo ESATTO scritto da noi, mai una riformulazione.

TEMPI (RNF-02): tutto si conclude entro TEMPO_MASSIMO secondi, qualunque cosa faccia l'LLM;
poi si passa al testo prefissato.
"""
import json
import os
import re
import threading
import time
import urllib.error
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
# Le versioni molto vecchie di Ollama non accettano lo schema JSON: se succede, si passa a "json"
_SCHEMA_SUPPORTATO = True

FONTE_LLM = "assistente IA"
FONTE_RISERVA = "testo automatico"

APERTURE = {
    "Pericoloso": "L'analisi indica che questo contenuto è molto probabilmente una truffa (phishing)",
    "Sospetto": "L'analisi indica che questo contenuto potrebbe essere una truffa (phishing)",
    "Sicuro": "L'analisi non ha trovato segnali tipici delle truffe (phishing)",
}
# Verdetto Sicuro ma con qualche segnale debole: dire "nessun segnale" contraddirebbe i fatti successivi
APERTURA_SICURO_CON_SEGNALI = "L'analisi ha trovato solo segnali deboli, non abbastanza per considerarlo una truffa"


def apertura(esito: dict) -> str:
    """La frase con cui inizia la spiegazione (il fatto F0 e la spiegazione di riserva)."""
    if esito["verdetto"] == "Sicuro" and any(s["punti"] > 0 for s in esito["segnali"]):
        return APERTURA_SICURO_CON_SEGNALI
    return APERTURE[esito["verdetto"]]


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
2. I fatti sono in ordine di importanza: parti dai primi.
3. Scrivi da 2 a 3 frasi brevi (al massimo 25 parole ciascuna), in un italiano corretto e semplice, dando del tu al lettore. Evita i termini tecnici: se un fatto è tecnico, spiegalo con parole comuni.
4. Se riporti le parole del messaggio, mettile tra « ».
5. Per ogni frase indica in "fatti" gli identificativi dei fatti su cui si basa (es. ["F1", "F3"]).
6. In "consiglio" scegli l'identificativo del consiglio più adatto (es. "C2").
Rispondi SOLO con un oggetto JSON in questo formato:
{"spiegazione": [{"testo": "prima frase", "fatti": ["F0"]}, {"testo": "seconda frase", "fatti": ["F1", "F2"]}], "consiglio": "C1"}"""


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
    """Trasforma il risultato dell'analisi in un elenco di fatti numerati, IN ORDINE DI IMPORTANZA, e di consigli.

    Ogni fatto riceve un "peso": per le regole sono i loro punti; per il modello di IA un valore fisso
    in base alla forza del segnale. F0 (il verdetto) è sempre il primo.
    """
    verdetto, punteggio = esito["verdetto"], esito["punteggio"]
    spiegazione = esito.get("spiegazione") or {"url": [], "testo": None, "bonus_concordanza": False}
    candidati = []  # coppie (peso, testo del fatto)

    for scheda in spiegazione["url"]:
        chi = "Il link che hai inserito" if scheda["origine"] == "indirizzo inserito" else "Un link contenuto nel messaggio"
        candidati.append((3 + scheda["punteggio"] / 20,
                          f"{chi} è {scheda['indirizzo']} e ha un rischio di {scheda['punteggio']} su 100."))
        pezzi = _pezzi_evidenziati(scheda["segmenti"])
        for segnale in esito["segnali"]:
            if segnale.get("origine") == scheda["origine"] and segnale["punti"] > 0:
                dove = pezzi.get(segnale["descrizione"])
                dettaglio = f" (nell'indirizzo: {', '.join('«' + p + '»' for p in dove)})" if dove else ""
                candidati.append((segnale["punti"],
                                  f"Nel link: {_minuscola_iniziale(segnale['descrizione'])}{dettaglio}."))
        if verdetto == "Sicuro":
            if scheda["punteggio_modello"] < 40:
                candidati.append((5, "Secondo il modello di IA, il nome del sito non ha caratteristiche tipiche "
                                     "dei siti truffa."))
        else:
            scelti = [f for f in scheda["fattori_modello"]
                      if f["effetto"] == "aumenta il rischio" and f["forza"] != "debole"]
            for fattore in scelti[:2]:
                # per le caratteristiche sì/no il valore è sottinteso ("sì"); per i numeri lo mostriamo
                valore = "" if fattore["valore"] in ("sì", "no") else f" ({fattore['valore']})"
                candidati.append((20 if fattore["forza"] == "forte" else 12,
                                  "Secondo il modello di IA, il nome del sito ha una caratteristica tipica dei siti "
                                  f"truffa: {_minuscola_iniziale(fattore['descrizione'])}{valore}."))

    testo = spiegazione.get("testo")
    if testo:
        if testo["punteggio_modello"] >= 40:
            candidati.append((25, "Secondo il modello di IA, il contenuto del messaggio somiglia a quello di "
                                  "messaggi truffa noti."))
        for segnale in esito["segnali"]:
            if segnale.get("origine") == "testo" and segnale["punti"] > 0:
                candidati.append((segnale["punti"], f"Nel testo: {_minuscola_iniziale(segnale['descrizione'])}."))
        # Con verdetto Sicuro la "frase più sospetta" confonde il lettore ("sicuro, ma questa frase
        # fa pensare a una truffa"): la lasciamo solo nelle parti evidenziate, non nella spiegazione.
        if verdetto != "Sicuro":
            for frase in testo["frasi"][:2]:
                candidati.append((min(frase["punti"], 30),
                                  f"Secondo il modello di IA, la frase «{frase['testo'][:150].strip()}» è quella "
                                  "che più fa pensare a una truffa."))
    if spiegazione.get("bonus_concordanza"):
        candidati.append((8, "Sia il link sia il testo del messaggio sono sospetti, e questo rafforza il verdetto."))
    if verdetto == "Sicuro" and not any(s["punti"] > 0 for s in esito["segnali"]):
        candidati.append((4, "Non sono stati trovati segnali di allarme."))

    candidati.sort(key=lambda candidato: candidato[0], reverse=True)  # i più importanti per primi
    prima = f"{apertura(esito)}: verdetto «{verdetto}», con un rischio di {punteggio} su 100."
    testi = [prima] + [testo_fatto for _, testo_fatto in candidati][: FATTI_MASSIMI - 1]
    consigli = CONSIGLI["sicuro" if verdetto == "Sicuro" else "a_rischio"]
    return ([{"id": f"F{i}", "testo": t} for i, t in enumerate(testi)],
            [{"id": f"C{i + 1}", "testo": t} for i, t in enumerate(consigli)])


def schema_risposta(fatti: list[dict], consigli: list[dict]) -> dict:
    """Lo SCHEMA JSON che la risposta dell'LLM deve rispettare (Ollama lo impone durante la scrittura).

    "enum" = l'elenco dei soli valori ammessi: l'LLM non può citare fatti o consigli inesistenti.
    """
    return {
        "type": "object",
        "properties": {
            "spiegazione": {
                "type": "array", "minItems": 1, "maxItems": FRASI_MASSIME,
                "items": {
                    "type": "object",
                    "properties": {
                        "testo": {"type": "string"},
                        "fatti": {"type": "array", "minItems": 1,
                                  "items": {"type": "string", "enum": [f["id"] for f in fatti]}},
                    },
                    "required": ["testo", "fatti"],
                },
            },
            "consiglio": {"type": "string", "enum": [c["id"] for c in consigli]},
        },
        "required": ["spiegazione", "consiglio"],
    }


def prepara_richiesta(fatti: list[dict], consigli: list[dict]) -> dict:
    elenco_fatti = "\n".join(f"{f['id']}: {f['testo']}" for f in fatti)
    elenco_consigli = "\n".join(f"{c['id']}: {c['testo']}" for c in consigli)
    return {
        "messages": [
            {"role": "system", "content": ISTRUZIONI},
            {"role": "user", "content": f"FATTI (in ordine di importanza):\n{elenco_fatti}\n\nCONSIGLI:\n{elenco_consigli}"},
        ],
        "format": schema_risposta(fatti, consigli),
    }


# ------------------------------------------------------------------ 2. La chiamata all'LLM

def chiedi_a_ollama(richiesta: dict, tempo_massimo: float) -> str:
    """Manda la richiesta a Ollama e restituisce il testo della risposta."""
    global _SCHEMA_SUPPORTATO
    if not _SCHEMA_SUPPORTATO and isinstance(richiesta.get("format"), dict):
        richiesta = {**richiesta, "format": "json"}
    corpo = json.dumps({
        "model": MODELLO_LLM, "stream": False, **richiesta,
        "keep_alive": "30m",  # tiene il modello caricato in memoria per 30 minuti: le risposte successive sono più rapide
        "options": {"temperature": 0.2, "seed": 42, "num_predict": 300},
    }).encode("utf-8")
    domanda = urllib.request.Request(f"{INDIRIZZO_OLLAMA}/api/chat", data=corpo,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(domanda, timeout=tempo_massimo) as risposta:
            return json.loads(risposta.read())["message"]["content"]
    except urllib.error.HTTPError as errore:
        if errore.code == 400 and isinstance(richiesta.get("format"), dict):
            _SCHEMA_SUPPORTATO = False  # versione di Ollama senza schemi: riproviamo con il semplice "json"
            return chiedi_a_ollama({**richiesta, "format": "json"}, tempo_massimo)
        raise


def _chiedi_con_scadenza(chiedi, richiesta: dict, secondi: float, posti: threading.BoundedSemaphore) -> str:
    """Esegue la richiesta in un thread separato e smette di ASPETTARLA allo scadere dei secondi.

    Così il tempo massimo è rispettato sempre, anche se la connessione si comporta in modo strano.
    Il "posto" occupato presso l'LLM viene liberato solo quando la richiesta è davvero finita.
    """
    risultato = {}
    finito = threading.Event()

    def lavoro():
        try:
            risultato["risposta"] = chiedi(richiesta, secondi + 1)
        except Exception as errore:  # noqa: BLE001 - l'errore viene riportato a chi aspetta
            risultato["errore"] = errore
        finally:
            posti.release()
            finito.set()

    threading.Thread(target=lavoro, daemon=True).start()
    if not finito.wait(secondi):
        raise TimeoutError(f"nessuna risposta entro {secondi:.1f} secondi")
    if "errore" in risultato:
        raise risultato["errore"]
    return risultato["risposta"]


def riscalda_llm() -> None:
    """All'avvio del server carichiamo il modello nella scheda video, così la prima spiegazione è veloce."""
    try:
        chiedi_a_ollama({"messages": [{"role": "user", "content": "Rispondi solo: ok"}]}, tempo_massimo=120)
        print(f"Assistente IA pronto ({MODELLO_LLM}).")
    except Exception as errore:  # noqa: BLE001 - non deve mai bloccare il server
        print(f"ATTENZIONE: assistente IA non disponibile ({errore}). Si useranno le spiegazioni automatiche.")


def _identificativo(valore) -> str:
    return str(valore).strip("[] ").upper()


def leggi_risposta(grezza: str) -> tuple[list[dict], str | None]:
    """Dal JSON dell'LLM a (frasi [{testo, fatti}], identificativo del consiglio).

    Tollera piccole imprecisioni e anche il formato precedente {"frasi": [...]}, in cui il consiglio
    era una frase che citava solo un consiglio (C1, C2...).
    """
    try:
        dati = json.loads(grezza)
    except (json.JSONDecodeError, TypeError):
        return [], None
    if not isinstance(dati, dict):
        return [], None
    elenco = dati.get("spiegazione", dati.get("frasi"))
    if not isinstance(elenco, list):
        return [], None

    frasi = []
    for frase in elenco:
        if not isinstance(frase, dict) or not isinstance(frase.get("testo"), str):
            continue
        fatti = frase.get("fatti", [])
        if isinstance(fatti, str):
            fatti = re.split(r"[,\s]+", fatti)
        testo = frase["testo"]
        fatti = list(fatti) + re.findall(r"\[([FC]\d+)\]", testo)  # identificativi scritti dentro il testo
        testo = re.sub(r"\s*\[[FC]\d+\]", "", testo).strip()
        if testo and testo[-1] not in ".!?…»\"":
            testo += "."  # ogni frase deve finire con un segno di punteggiatura
        identificativi = [_identificativo(f) for f in fatti if _identificativo(f)]
        frasi.append({"testo": testo, "fatti": list(dict.fromkeys(identificativi))})

    consiglio = _identificativo(dati["consiglio"]) if isinstance(dati.get("consiglio"), str) else None
    solo_consigli = [f for f in frasi if f["fatti"] and all(i.startswith("C") for i in f["fatti"])]
    if consiglio is None and solo_consigli:
        consiglio = solo_consigli[0]["fatti"][0]
    return [f for f in frasi if f not in solo_consigli], consiglio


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
    frasi = [f"{apertura(esito)}, con un rischio di {esito['punteggio']} su 100."]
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
    richiesta = prepara_richiesta(fatti, consigli)
    tentativi, proposte_totali, valide_totali = [], 0, 0
    risultato = None

    for numero in range(2):  # al massimo 2 tentativi
        rimasto = scadenza - time.monotonic()
        if rimasto < (1.0 if numero == 0 else TEMPO_MINIMO_PER_RIPROVARE):
            break  # non c'è abbastanza tempo per (ri)provare

        # Aspettiamo il nostro turno: al massimo N richieste all'LLM nello stesso momento
        posti = _POSTI_LLM
        if not posti.acquire(timeout=max(rimasto - 0.5, 0.05)):
            tentativi.append({"errore": "assistente occupato da altre richieste"})
            break
        try:
            grezza = _chiedi_con_scadenza(chiedi, richiesta, max(scadenza - time.monotonic(), 0.1), posti)
        except Exception as errore:  # noqa: BLE001 - qualsiasi problema -> testo di riserva
            tentativi.append({"errore": f"{type(errore).__name__}: {errore}"[:200]})
            break

        # Controlliamo ogni frase proposta
        proposte, id_consiglio = leggi_risposta(grezza)
        valide, scartate = [], []
        for frase in proposte:
            motivo = verifica_frase(frase, fatti_per_id, esito["verdetto"])
            if motivo is None:
                valide.append(frase)
            else:
                scartate.append({"testo": frase["testo"], "motivo": motivo})
        proposte_totali += len(proposte)
        valide_totali += len(valide)
        tentativo = {"proposte": len(proposte), "valide": len(valide), "scartate": scartate}
        if not proposte:
            tentativo["risposta"] = str(grezza)[:300]  # per capire cosa non andava
        tentativi.append(tentativo)

        spiegazione = [f["testo"] for f in valide if any(i.startswith("F") for i in f["fatti"])][:FRASI_MASSIME]
        if spiegazione:  # almeno una frase valida basata sui fatti: va bene così
            # Il consiglio è il TESTO ESATTO scritto da noi (sempre corretto e adatto al verdetto)
            consiglio = fatti_per_id[id_consiglio] if id_consiglio and id_consiglio.startswith("C") \
                and id_consiglio in fatti_per_id else consigli[0]["testo"]
            risultato = {"fonte": FONTE_LLM, "frasi": spiegazione, "consiglio": consiglio}
            break

    motivo_riserva = None
    if risultato is None:
        if not tentativi:
            motivo_riserva = "tempo insufficiente"
        elif "errore" in tentativi[-1]:
            motivo_riserva = tentativi[-1]["errore"]
        elif tentativi[-1]["proposte"] == 0:
            motivo_riserva = "risposta non leggibile"
        else:
            motivo_riserva = "nessuna frase valida"
        risultato = spiegazione_di_riserva(esito, fatti, consigli)

    return {
        **risultato,
        "motivo_riserva": motivo_riserva,
        "frasi_scartate": proposte_totali - valide_totali,
        # FEDELTÀ (RNF-06): quota di frasi proposte dall'LLM che hanno superato il controllo
        "fedelta": round(valide_totali / proposte_totali, 3) if proposte_totali else None,
        "tentativi": tentativi,
        "fatti": fatti,
        "secondi": round(time.monotonic() - inizio, 2),
    }
