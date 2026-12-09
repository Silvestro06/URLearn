"""Pulizia del testo prima di darlo al modello. Usata sia nell'addestramento sia dal server."""
import re

from backend.ml.mascheramento import maschera_dati_personali
from backend.ml.regole_testo import ESPRESSIONE_LINK

LUNGHEZZA_MASSIMA = 2000


def pulisci_testo(testo: str) -> str:
    """Sostituisce i link con [link], nasconde i dati personali e toglie gli spazi superflui.

    Perché: i link li analizza già il modello degli URL; i dati personali (email, telefoni, nomi)
    non devono influenzare il verdetto e nei dataset sono spesso "scorciatoie" (es. '@enron.com',
    il nome 'Vince' nelle email aziendali). Lo stesso mascheramento si usa dal server: così il
    modello vede i testi sempre nello stesso modo.
    """
    testo = ESPRESSIONE_LINK.sub(" [link] ", testo)
    testo, _ = maschera_dati_personali(testo)
    testo = re.sub(r"\s+", " ", testo).strip()
    return testo[:LUNGHEZZA_MASSIMA]
