"""Analisi del testo di un'email o di un SMS: modello multilingue + regole sul testo."""
import os
from functools import lru_cache
from pathlib import Path

import joblib

from backend.ml.analizzatore_url import ModelloNonDisponibile
from backend.ml.preparazione_testo import pulisci_testo
from backend.ml.punteggio import probabilita_a_punteggio, punteggio_con_regole, verdetto_da_punteggio
from backend.ml.regole_testo import estrai_link, segnali_testo

PERCORSO_MODELLO_TESTO = Path(os.getenv(
    "URLEARN_MODELLO_TESTO",
    Path(__file__).parent.parent.parent / "ml" / "models" / "modello_testo.joblib",
))


@lru_cache(maxsize=1)
def carica_modello_testo() -> dict:
    """Carica UNA sola volta il classificatore e il modello multilingue."""
    if not PERCORSO_MODELLO_TESTO.exists():
        raise ModelloNonDisponibile(
            f"Modello non trovato in {PERCORSO_MODELLO_TESTO}. Esegui: python -m ml.addestra_modello_testo"
        )
    from sentence_transformers import SentenceTransformer  # libreria pesante: la carichiamo solo qui

    pacchetto = joblib.load(PERCORSO_MODELLO_TESTO)
    pacchetto["codificatore"] = SentenceTransformer(pacchetto["nome_modello_embedding"])
    return pacchetto


def analizza_testo(testo: str) -> dict:
    pacchetto = carica_modello_testo()
    vettore = pacchetto["codificatore"].encode(
        [pulisci_testo(testo)], normalize_embeddings=True, convert_to_numpy=True
    )
    probabilita = float(pacchetto["classificatore"].predict_proba(vettore)[0, 1])
    punteggio_modello = probabilita_a_punteggio(
        probabilita, pacchetto["soglia_sospetto"], pacchetto["soglia_pericoloso"]
    )
    segnali = segnali_testo(testo)
    punteggio = punteggio_con_regole(punteggio_modello, segnali)
    return {
        "punteggio": punteggio,
        "verdetto": verdetto_da_punteggio(punteggio),
        "probabilita_modello": round(probabilita, 4),
        "punteggio_modello": round(punteggio_modello),
        "segnali": segnali,
        "link": estrai_link(testo),
    }
