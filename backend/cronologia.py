"""Cronologia (Tappa 8): cosa salvare di ogni analisi e come ricostruire la pagina dei risultati (RF-11, RF-13).

Quando si riapre un'analisi dalla cronologia NON la rifacciamo: rileggiamo dal database ciò che
avevamo salvato e lo rimettiamo nella STESSA forma del risultato di una nuova analisi.
Così la pagina può disegnarlo con lo stesso codice, e si vede esattamente il risultato di allora
(anche se nel frattempo i modelli sono cambiati).
"""
import json

from pydantic import BaseModel, ValidationError

from backend.ml.mascheramento import descrivi_dati_nascosti
from backend.schemas import Segnale, Spiegazione


def fattori_da_salvare(esito: dict, nascosti: dict) -> dict:
    """Ciò che salviamo nella colonna "fattori", oltre a verdetto e punteggio.

    È tutto il necessario per ridisegnare la pagina: i segnali trovati, la spiegazione XAI
    (parti evidenziate, fattori del modello, frasi sospette), i punteggi parziali e quanti
    dati personali erano stati nascosti (solo QUANTI, mai i dati stessi).
    """
    return {
        "segnali": esito["segnali"],
        "spiegazione": esito["spiegazione"],
        "punteggio_url": esito.get("punteggio_url"),
        "punteggio_testo": esito.get("punteggio_testo"),
        "dati_nascosti": nascosti,
    }


def _leggi_json(testo):
    try:
        return json.loads(testo) if testo else None
    except (TypeError, ValueError):  # testo rovinato: meglio una pagina senza dettagli che un errore
        return None


def _valido(modello: type[BaseModel], dati) -> bool:
    """True se "dati" ha la forma prevista da "modello" (es. un segnale con id, punti e descrizione)."""
    if dati is None:
        return False
    try:
        modello.model_validate(dati)
        return True
    except ValidationError:
        return False


def risultato_salvato(riga: dict, da_cronologia: bool = False) -> dict:
    """Trasforma una riga del database nel risultato completo, come quello di una nuova analisi.

    Funziona anche con le analisi salvate dalle versioni precedenti di URLearn, che avevano meno
    informazioni: ciò che manca resta vuoto, invece di far fallire la pagina.
    """
    fattori = _leggi_json(riga.get("fattori"))
    if isinstance(fattori, list):          # Tappe 3-5: si salvava solo l'elenco dei segnali
        fattori = {"segnali": fattori}
    if not isinstance(fattori, dict):
        fattori = {}

    segnali = [segnale for segnale in fattori.get("segnali") or [] if _valido(Segnale, segnale)]
    spiegazione = fattori.get("spiegazione")
    if not _valido(Spiegazione, spiegazione):
        spiegazione = None
    nascosti = fattori.get("dati_nascosti") or {}

    return {
        "id": riga["id"],
        "creata_il": riga["creata_il"],
        "verdetto": riga["verdetto"],
        "punteggio": riga["punteggio"],
        "url": riga["url"],
        "testo": riga["testo"],
        "punteggio_url": fattori.get("punteggio_url"),
        "punteggio_testo": fattori.get("punteggio_testo"),
        "segnali": segnali,
        "spiegazione": spiegazione,
        "dati_nascosti": nascosti,
        "descrizione_dati_nascosti": descrivi_dati_nascosti(nascosti) if nascosti else None,
        "spiegazione_llm_stato": riga.get("spiegazione_stato") or "non_richiesta",
        "da_cronologia": da_cronologia,
    }
