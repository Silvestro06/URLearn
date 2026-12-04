"""Primo sguardo al dataset PhiUSIIL: quanti dati ci sono, come sono fatti, che differenze ci sono.

Esecuzione (dalla cartella principale del progetto):
    python -m ml.esplora_dataset
"""
from pathlib import Path

import pandas as pd

from backend.ml.caratteristiche_url import NOMI_CARATTERISTICHE, estrai_caratteristiche

FILE_DATASET = Path("ml/datasets/PhiUSIIL_Phishing_URL_Dataset.csv")

# 1) Carichiamo solo le due colonne che ci servono: l'indirizzo e l'etichetta
dati = pd.read_csv(FILE_DATASET, usecols=["URL", "label"])

# 2) Nel dataset 1 = legittimo e 0 = phishing. Noi preferiamo 1 = phishing (= "da segnalare").
dati["phishing"] = 1 - dati["label"]
dati = dati.drop(columns="label")

print("=" * 60)
print("1. QUANTI DATI CI SONO")
print("=" * 60)
print(f"Righe totali: {len(dati):,}".replace(",", "."))
print(dati["phishing"].value_counts().rename({0: "legittimi", 1: "phishing"}).to_string())
print(f"URL duplicati: {dati['URL'].duplicated().sum()}")

print("\n" + "=" * 60)
print("2. QUALCHE ESEMPIO")
print("=" * 60)
for valore, nome in [(0, "LEGITTIMI"), (1, "PHISHING")]:
    print(f"\n--- {nome} ---")
    for url in dati[dati["phishing"] == valore]["URL"].sample(5, random_state=42):
        print("  ", url)

print("\n" + "=" * 60)
print("3. DIFFERENZE TRA LE DUE CLASSI (su un campione di 20.000 URL)")
print("=" * 60)
campione = dati.sample(min(20_000, len(dati)), random_state=42)
caratteristiche = pd.DataFrame([estrai_caratteristiche(u) for u in campione["URL"]])
caratteristiche["phishing"] = campione["phishing"].to_numpy()

medie = caratteristiche.groupby("phishing")[NOMI_CARATTERISTICHE].mean().T
medie.columns = ["media legittimi", "media phishing"]
print(medie.round(2).to_string())

print("\n" + "=" * 60)
print("4. CONTROLLO IMPORTANTE: gli URL hanno un percorso dopo il dominio?")
print("=" * 60)
ha_percorso = caratteristiche["lunghezza_percorso"] > 1
for valore, nome in [(0, "legittimi"), (1, "phishing")]:
    quota = ha_percorso[caratteristiche["phishing"] == valore].mean() * 100
    print(f"  {nome:10s}: {quota:5.1f}% hanno un percorso (es. /login/pagina)")
