"""Dimostrazione: il modello multilingue capisce che frasi con lo stesso significato sono "vicine",
anche se sono scritte in lingue diverse.

Esecuzione:
    python -m ml.prova_embedding
"""
from sentence_transformers import SentenceTransformer, util

NOME_MODELLO = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

frasi = [
    "Your account has been suspended, verify your password immediately.",  # 0 inglese, phishing
    "Il tuo conto è stato sospeso, verifica subito la tua password.",       # 1 italiano, phishing
    "See you tomorrow at 6pm in the library.",                             # 2 inglese, normale
    "Ci vediamo domani alle 18 in biblioteca.",                            # 3 italiano, normale
]

print("Caricamento del modello (la prima volta lo scarica: circa 470 MB)...")
modello = SentenceTransformer(NOME_MODELLO)

vettori = modello.encode(frasi, normalize_embeddings=True)
print(f"\nOgni frase è diventata un elenco di {vettori.shape[1]} numeri (un 'vettore').")
print("Primi 5 numeri della frase 1:", [round(float(x), 3) for x in vettori[1][:5]])

somiglianza = util.cos_sim(vettori, vettori)
print("\nSomiglianza tra le frasi (1 = stesso significato, 0 = nessuna relazione):\n")
print("        " + "".join(f"frase {i}  " for i in range(len(frasi))))
for i in range(len(frasi)):
    print(f"frase {i} " + "".join(f"  {float(somiglianza[i][j]):.2f}   " for j in range(len(frasi))))
