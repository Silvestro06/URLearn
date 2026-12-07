"""Primo sguardo ai dataset di testi (email e SMS).

Esecuzione (dalla cartella principale del progetto, con .venv attivo):
    python -m ml.esplora_testi
"""
import pandas as pd
from sklearn.feature_extraction.text import CountVectorizer

from backend.ml.regole_testo import segnali_testo
from ml.carica_testi import FILE_EMAIL, carica_tutti, colonne_disponibili


def titolo(testo):
    print("\n" + "=" * 70 + f"\n{testo}\n" + "=" * 70)


titolo("0. COLONNE DEI FILE EMAIL (controllo che siano quelle attese)")
for nome in FILE_EMAIL:
    print(f"  {nome}: {colonne_disponibili(nome)}")

dati = carica_tutti()

titolo("1. QUANTI TESTI CI SONO (dopo aver tolto vuoti e duplicati)")
tabella = dati.groupby(["fonte", "phishing"]).size().unstack(fill_value=0)
tabella.columns = ["legittimi", "phishing/spam"]
print(tabella.to_string())
print(f"\nTotale: {len(dati):,}")

titolo("2. LUNGHEZZA DEI TESTI (numero di caratteri, valore mediano)")
print(dati.assign(lunghezza=dati["testo"].str.len())
      .groupby(["fonte", "phishing"])["lunghezza"].median().unstack().rename(columns={0: "legittimi", 1: "phishing"})
      .to_string())

titolo("3. QUALCHE ESEMPIO (primi 250 caratteri)")
for valore, nome in [(0, "LEGITTIMI"), (1, "PHISHING/SPAM")]:
    print(f"\n--- {nome} ---")
    for testo in dati[dati["phishing"] == valore]["testo"].sample(4, random_state=7):
        print("  >", testo[:250].replace("\n", " "), "\n")

titolo("4. CONTROLLO SCORCIATOIE: parole molto più frequenti in una sola classe")
print("Se in cima compaiono NOMI di persone o aziende, date o parole tecniche che non c'entrano")
print("con il phishing, il modello rischia di imparare quelle invece del vero contenuto.\n")
campione = dati.sample(min(20_000, len(dati)), random_state=42)
contatore = CountVectorizer(binary=True, min_df=30, token_pattern=r"(?u)\b[^\W\d_]{3,}\b")
matrice = contatore.fit_transform(campione["testo"])
parole = contatore.get_feature_names_out()
etichette = campione["phishing"].to_numpy()
quota_phishing = pd.Series(matrice[etichette == 1].mean(axis=0).A1, index=parole)
quota_legittimi = pd.Series(matrice[etichette == 0].mean(axis=0).A1, index=parole)
rapporto = (quota_phishing + 0.001) / (quota_legittimi + 0.001)
for descrizione, scelte in [("PHISHING/SPAM", rapporto.nlargest(25)), ("LEGITTIMI", rapporto.nsmallest(25))]:
    print(f"--- Parole tipiche dei {descrizione} (% di testi che le contengono) ---")
    for parola in scelte.index:
        print(f"  {parola:18s} phishing {quota_phishing[parola] * 100:5.1f}%   legittimi {quota_legittimi[parola] * 100:5.1f}%")
    print()

titolo("5. QUANTO FUNZIONANO LE NOSTRE REGOLE SUL TESTO? (campione di 5.000)")
piccolo = dati.sample(min(5_000, len(dati)), random_state=1)
piccolo["punti_regole"] = [sum(s["punti"] for s in segnali_testo(t)) for t in piccolo["testo"]]
print(piccolo.groupby("phishing")["punti_regole"].describe()[["mean", "50%", "75%", "max"]]
      .rename(index={0: "legittimi", 1: "phishing"}).round(1).to_string())
