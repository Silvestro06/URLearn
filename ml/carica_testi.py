"""Caricamento dei dataset di testi, uniformati in un'unica tabella: testo | phishing (0/1) | fonte.

Usato sia dall'esplorazione sia dall'addestramento, così i dati sono sempre preparati allo stesso modo.
"""
import csv
from pathlib import Path

import pandas as pd

CARTELLA = Path("ml/datasets")

# file -> nome della fonte (dataset Zenodo 8339691, licenza CC BY 4.0)
FILE_EMAIL = {
    "Nazario_5.csv": "email Nazario (phishing) + email legittime",
    "Nigerian_5.csv": "email truffa 'nigeriana' + email legittime",
}
FILE_SMS = "SMSSpamCollection"  # UCI SMS Spam Collection (id 228)
FILE_SINTETICI = "testi_sintetici.csv"  # generati con Qwen da ml/genera_testi_sintetici.py


def colonne_disponibili(nome_file: str) -> list[str]:
    return list(pd.read_csv(CARTELLA / nome_file, nrows=0).columns)


def carica_email(nome_file: str, fonte: str) -> pd.DataFrame:
    dati = pd.read_csv(CARTELLA / nome_file, encoding_errors="replace", low_memory=False)
    dati.columns = [c.strip().lower() for c in dati.columns]
    if "body" not in dati.columns or "label" not in dati.columns:
        raise SystemExit(f"{nome_file}: mancano le colonne 'body' o 'label'. Colonne trovate: {list(dati.columns)}")
    oggetto = dati["subject"].fillna("").astype(str) if "subject" in dati.columns else ""
    testo = (oggetto + "\n" + dati["body"].fillna("").astype(str)).str.strip()
    return pd.DataFrame({"testo": testo, "phishing": dati["label"].astype(int), "fonte": fonte})


def carica_sms() -> pd.DataFrame:
    dati = pd.read_csv(CARTELLA / FILE_SMS, sep="\t", header=None, names=["etichetta", "testo"],
                       quoting=csv.QUOTE_NONE, encoding="utf-8", encoding_errors="replace")
    return pd.DataFrame({
        "testo": dati["testo"].astype(str).str.strip(),
        "phishing": (dati["etichetta"] == "spam").astype(int),  # attenzione: spam, non solo phishing
        "fonte": "SMS (spam/non spam)",
    })


def carica_sintetici() -> pd.DataFrame:
    dati = pd.read_csv(CARTELLA / FILE_SINTETICI)
    return pd.DataFrame({"testo": dati["testo"].astype(str), "phishing": dati["phishing"].astype(int),
                         "fonte": "notifiche sintetiche (Qwen, 5 lingue)"})


def carica_tutti() -> pd.DataFrame:
    parti = [carica_email(nome, fonte) for nome, fonte in FILE_EMAIL.items()] + [carica_sms()]
    if (CARTELLA / FILE_SINTETICI).exists():
        parti.append(carica_sintetici())
    else:
        print(f"ATTENZIONE: {FILE_SINTETICI} non trovato: il modello non conoscerà le notifiche legittime")
    dati = pd.concat(parti, ignore_index=True)
    dati = dati[dati["testo"].str.len() >= 10]                  # testi vuoti o quasi
    dati = dati.drop_duplicates(subset="testo").reset_index(drop=True)
    return dati


def carica_test_italiano(percorso: Path) -> pd.DataFrame:
    """Legge un file di test (colonne: testo, phishing, tipo). Accetta virgola o punto e virgola (Excel)."""
    dati = pd.read_csv(percorso, sep=None, engine="python", encoding="utf-8-sig")
    dati.columns = [c.strip().lower() for c in dati.columns]
    dati = dati.dropna(subset=["testo", "phishing"]).reset_index(drop=True)
    dati["testo"] = dati["testo"].astype(str)
    dati["phishing"] = dati["phishing"].astype(int)
    if "tipo" not in dati.columns:
        dati["tipo"] = "?"
    return dati
