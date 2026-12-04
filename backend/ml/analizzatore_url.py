"""Analisi completa di un URL: modello sul nome del sito + regole sul resto dell'indirizzo."""
import os
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

from backend.ml.caratteristiche_url import caratteristiche_dominio
from backend.ml.punteggio import probabilita_a_punteggio, verdetto_da_punteggio
from backend.ml.regole_url import segnali_resto_url

PERCORSO_MODELLO = Path(os.getenv(
    "URLEARN_MODELLO_URL",
    Path(__file__).parent.parent.parent / "ml" / "models" / "modello_url.joblib",
))


class ModelloNonDisponibile(Exception):
    """Il file del modello non esiste: bisogna prima eseguire l'addestramento."""


@lru_cache(maxsize=1)
def carica_modello() -> dict:
    """Carica il modello UNA sola volta e lo tiene in memoria (lru_cache ricorda il risultato)."""
    if not PERCORSO_MODELLO.exists():
        raise ModelloNonDisponibile(
            f"Modello non trovato in {PERCORSO_MODELLO}. Esegui: python -m ml.addestra_modello_url"
        )
    return joblib.load(PERCORSO_MODELLO)


def analizza_url(url: str) -> dict:
    pacchetto = carica_modello()
    modello = pacchetto["modello"]

    riga = pd.DataFrame([caratteristiche_dominio(url)], columns=pacchetto["caratteristiche"])
    probabilita = float(modello.predict_proba(riga)[0, 1])
    punteggio_dominio = probabilita_a_punteggio(
        probabilita, pacchetto["soglia_sospetto"], pacchetto["soglia_pericoloso"]
    )

    segnali = segnali_resto_url(url)
    punti_regole = sum(s["punti"] for s in segnali)
    punteggio = min(100, round(punteggio_dominio + punti_regole))

    return {
        "punteggio": punteggio,
        "verdetto": verdetto_da_punteggio(punteggio),
        "probabilita_dominio": round(probabilita, 4),
        "punteggio_dominio": round(punteggio_dominio),
        "segnali": segnali,
    }
