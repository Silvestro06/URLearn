"""Pulizia del testo prima di darlo al modello. Usata sia nell'addestramento sia dal server."""
import re

from backend.ml.regole_testo import ESPRESSIONE_LINK

ESPRESSIONE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
LUNGHEZZA_MASSIMA = 2000


def pulisci_testo(testo: str) -> str:
    """Sostituisce link e indirizzi email con segnaposto e toglie gli spazi superflui.

    Perché: i link li analizza già il modello degli URL, e gli indirizzi email dei dataset
    (es. '@enron.com') sono scorciatoie che non c'entrano con il phishing.
    """
    testo = ESPRESSIONE_LINK.sub(" [link] ", testo)
    testo = ESPRESSIONE_EMAIL.sub(" [email] ", testo)
    testo = re.sub(r"\s+", " ", testo).strip()
    return testo[:LUNGHEZZA_MASSIMA]
