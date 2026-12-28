"""Usato SOLO mentre Docker costruisce l'immagine del server (Tappa 10c).

1. Controlla che ci siano i modelli addestrati in ml/models (non sono su GitHub: vanno copiati).
2. Scarica il modello che trasforma i testi in numeri (embedding), proprio quello indicato dentro
   ml/models/modello_testo.joblib. Così il modello finisce DENTRO l'immagine e il server, una volta
   avviato, non ha bisogno di Internet.
"""
import sys
from pathlib import Path

MODELLI = Path(__file__).resolve().parent.parent / "ml" / "models"
NECESSARI = ("modello_url.joblib", "modello_testo.joblib")


def main() -> int:
    mancanti = [nome for nome in NECESSARI if not (MODELLI / nome).is_file()]
    if mancanti:
        print(f"ERRORE: mancano i modelli addestrati in ml/models: {', '.join(mancanti)}")
        print("Non sono su GitHub: copiali nella cartella ml/models del progetto e ricostruisci l'immagine.")
        return 1

    import joblib
    from sentence_transformers import SentenceTransformer

    nome = joblib.load(MODELLI / "modello_testo.joblib")["nome_modello_embedding"]
    print(f"Scarico il modello di embedding {nome} ...")
    SentenceTransformer(nome)
    print("Fatto: il modello è salvato nell'immagine.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
