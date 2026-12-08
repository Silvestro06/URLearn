"""Addestramento del modello che valuta il NOME DEL SITO (dominio) di un URL.

Esecuzione (dalla cartella principale del progetto, con .venv attivo):
    python -m ml.addestra_modello_url

Produce:
    ml/models/modello_url.joblib     -> il modello addestrato (NON va su GitHub)
    ml/models/modello_url_info.json  -> versioni, dati usati, risultati (VA su GitHub: RNF-23)
"""
import json
import platform
import random
from datetime import datetime, timezone
from pathlib import Path

import joblib
import lightgbm
import numpy as np
import pandas as pd
import sklearn
from lightgbm import LGBMClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from backend.ml.caratteristiche_url import (
    CARATTERISTICHE_DOMINIO,
    caratteristiche_dominio,
    dominio_registrato_di,
)

SEED = 42                    # "seme" dei numeri casuali: stesso seme = stessi risultati (RNF-23)
# RNF-04 consente al massimo il 5% di falsi allarmi per il SISTEMA INTERO. È un "budget" da
# dividere: 4% al modello, così resta circa l'1% per le regole (versione 3.1). Con il 5% tutto
# al modello, le regole portavano il totale oltre il limite (6,2% nella verifica dell'8 dicembre).
FPR_SOSPETTO = 0.04
FPR_PERICOLOSO = 0.01        # al massimo 1% di falsi allarmi per il verdetto "Pericoloso"

FILE_DATASET = Path("ml/datasets/PhiUSIIL_Phishing_URL_Dataset.csv")

# Siti legittimi aggiuntivi dalla classifica Tranco. Usiamo SOLO le posizioni da 100.001 a 300.000:
# il test indipendente usa le prime 100.000, quindi i due insiemi non si sovrappongono mai.
FILE_TRANCO = Path("ml/datasets/tranco_domini.csv")
TRANCO_DA, TRANCO_A = 100_001, 300_000
CARTELLA_MODELLI = Path("ml/models")


def titolo(testo):
    print("\n" + "=" * 64 + f"\n{testo}\n" + "=" * 64)


# ------------------------------------------------------------------ 1. Dati
def carica_dati():
    dati = pd.read_csv(FILE_DATASET, usecols=["URL", "label"])
    righe_iniziali = len(dati)
    dati["phishing"] = 1 - dati["label"]          # nel dataset 1 = legittimo: invertiamo
    dati["fonte"] = "PhiUSIIL"

    righe_tranco = 0
    if FILE_TRANCO.exists():
        tranco = pd.read_csv(FILE_TRANCO, header=None, names=["posizione", "dominio"])
        tranco = tranco[tranco["posizione"].between(TRANCO_DA, TRANCO_A)]
        righe_tranco = len(tranco)
        dati = pd.concat([dati, pd.DataFrame(
            {"URL": tranco["dominio"].astype(str), "phishing": 0, "fonte": "Tranco 100k-300k"}
        )], ignore_index=True)
    else:
        print(f"ATTENZIONE: {FILE_TRANCO} non trovato, uso solo PhiUSIIL")

    dati["host"] = dati["URL"].map(dominio_registrato_di)   # es. "mail.google.com" -> "google.com"
    dati = dati[dati["host"] != ""]

    # Lo stesso dominio con etichette diverse è un dato contraddittorio: lo togliamo
    etichette_per_host = dati.groupby("host")["phishing"].nunique()
    ambigui = set(etichette_per_host[etichette_per_host > 1].index)
    dati = dati[~dati["host"].isin(ambigui)]

    # Il modello guarda solo il dominio registrato: teniamo UNA riga per ogni dominio
    dati = dati.drop_duplicates(subset="host").reset_index(drop=True)
    dati["gruppo"] = dati["host"]

    print(f"Righe nel file PhiUSIIL:           {righe_iniziali:,}")
    print(f"Siti legittimi aggiunti da Tranco: {righe_tranco:,}")
    print(f"Domini con etichette in conflitto: {len(ambigui):,} (rimossi)")
    print(f"Domini registrati unici usati:     {len(dati):,}")
    print(dati["phishing"].value_counts().rename({0: "  legittimi", 1: "  phishing"}).to_string())
    print(dati.groupby(["fonte", "phishing"]).size().rename("domini").to_string())
    return dati, {"righe_file": righe_iniziali, "siti_tranco_aggiunti": righe_tranco,
                  "siti_ambigui_rimossi": len(ambigui), "siti_unici": len(dati)}


def dividi(dati):
    """70% addestramento, 15% validazione, 15% test. I siti dello stesso dominio stanno nello stesso gruppo."""
    divisore = GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=SEED)
    idx_train, idx_resto = next(divisore.split(dati, groups=dati["gruppo"]))
    resto = dati.iloc[idx_resto]
    divisore = GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=SEED)
    idx_val, idx_test = next(divisore.split(resto, groups=resto["gruppo"]))
    parti = {"addestramento": dati.iloc[idx_train], "validazione": resto.iloc[idx_val], "test": resto.iloc[idx_test]}
    for nome, parte in parti.items():
        print(f"  {nome:14s}: {len(parte):7,} siti  ({parte['phishing'].mean() * 100:4.1f}% phishing)")
    return parti


def tabella_caratteristiche(parte):
    return pd.DataFrame([caratteristiche_dominio(h) for h in parte["host"]], columns=CARATTERISTICHE_DOMINIO)


# ------------------------------------------------------------------ 2. Misure
def soglia_per_fpr(y, prob, fpr_massimo):
    """La soglia più bassa (= più phishing scoperti) che rispetta il limite di falsi allarmi."""
    prob_legittimi = prob[y == 0]
    return float(np.quantile(prob_legittimi, 1 - fpr_massimo, method="higher")) + 1e-9


def misure(y, prob, soglia):
    previsti = (prob >= soglia).astype(int)
    vn, fp, fn, vp = confusion_matrix(y, previsti, labels=[0, 1]).ravel()
    return {
        "recall": vp / max(vp + fn, 1),
        "fpr": fp / max(fp + vn, 1),
        "precisione": vp / max(vp + fp, 1),
        "veri_positivi": int(vp), "falsi_negativi": int(fn),
        "falsi_positivi": int(fp), "veri_negativi": int(vn),
    }


def stampa_misure(nome, m):
    esito = "OK" if m["recall"] >= 0.90 and m["fpr"] <= 0.05 else "NON RAGGIUNTO"
    print(f"  {nome:30s} Recall {m['recall'] * 100:5.1f}% | Falsi allarmi {m['fpr'] * 100:4.1f}% "
          f"| Precisione {m['precisione'] * 100:5.1f}%  -> obiettivo RNF-04: {esito}")


# ------------------------------------------------------------------ 3. Programma principale
def main():
    random.seed(SEED)
    np.random.seed(SEED)

    titolo("1. CARICAMENTO E PULIZIA DEI DATI")
    dati, info_dati = carica_dati()

    titolo("2. DIVISIONE IN ADDESTRAMENTO / VALIDAZIONE / TEST")
    parti = dividi(dati)
    print("\nCalcolo delle caratteristiche (circa un minuto)...")
    X = {nome: tabella_caratteristiche(p) for nome, p in parti.items()}
    y = {nome: p["phishing"].to_numpy() for nome, p in parti.items()}

    titolo("3. MODELLO DI CONFRONTO: regressione logistica (semplice)")
    confronto = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, random_state=SEED))
    confronto.fit(X["addestramento"], y["addestramento"])
    prob_val = confronto.predict_proba(X["validazione"])[:, 1]
    prob_test = confronto.predict_proba(X["test"])[:, 1]
    soglia = soglia_per_fpr(y["validazione"], prob_val, FPR_SOSPETTO)
    m_confronto = misure(y["test"], prob_test, soglia)
    stampa_misure("Regressione logistica (test)", m_confronto)

    titolo("4. MODELLO PRINCIPALE: LightGBM")
    modello = LGBMClassifier(
        n_estimators=1000, learning_rate=0.05, num_leaves=31,
        subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
        random_state=SEED, deterministic=True, verbose=-1,
    )
    modello.fit(
        X["addestramento"], y["addestramento"],
        eval_X=X["validazione"], eval_y=y["validazione"],
        callbacks=[lightgbm.early_stopping(50, verbose=False)],
    )
    print(f"  Alberi usati (fermata anticipata): {modello.best_iteration_}")

    prob_val = modello.predict_proba(X["validazione"])[:, 1]
    prob_test = modello.predict_proba(X["test"])[:, 1]
    soglia_sospetto = soglia_per_fpr(y["validazione"], prob_val, FPR_SOSPETTO)
    soglia_pericoloso = max(soglia_per_fpr(y["validazione"], prob_val, FPR_PERICOLOSO), soglia_sospetto)
    print(f"  Soglia 'Sospetto'   (scelta sulla validazione): probabilità >= {soglia_sospetto:.3f}")
    print(f"  Soglia 'Pericoloso' (scelta sulla validazione): probabilità >= {soglia_pericoloso:.3f}")

    titolo("5. RISULTATI SUL TEST (dati MAI visti durante l'addestramento)")
    m_test = misure(y["test"], prob_test, soglia_sospetto)
    m_test_pericoloso = misure(y["test"], prob_test, soglia_pericoloso)
    auc = roc_auc_score(y["test"], prob_test)
    stampa_misure("LightGBM, soglia Sospetto", m_test)
    stampa_misure("LightGBM, soglia Pericoloso", m_test_pericoloso)
    print(f"  AUC (qualità complessiva, 0.5 = a caso, 1 = perfetto): {auc:.3f}")
    print("\n  Tabella degli errori (soglia Sospetto):")
    print(f"    phishing scoperti      (veri positivi):  {m_test['veri_positivi']:6,}")
    print(f"    phishing sfuggiti      (falsi negativi): {m_test['falsi_negativi']:6,}")
    print(f"    legittimi segnalati    (falsi positivi): {m_test['falsi_positivi']:6,}")
    print(f"    legittimi riconosciuti (veri negativi):  {m_test['veri_negativi']:6,}")

    titolo("6. QUALI INDIZI CONTANO DI PIÙ PER IL MODELLO")
    importanza = pd.Series(
        modello.booster_.feature_importance(importance_type="gain"), index=CARATTERISTICHE_DOMINIO
    )
    importanza = (100 * importanza / importanza.sum()).sort_values(ascending=False)
    for nome, valore in importanza.items():
        print(f"  {nome:28s} {valore:5.1f}%  {'#' * int(valore / 2)}")

    titolo("7. SALVATAGGIO")
    CARTELLA_MODELLI.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {"modello": modello, "caratteristiche": CARATTERISTICHE_DOMINIO,
         "soglia_sospetto": soglia_sospetto, "soglia_pericoloso": soglia_pericoloso},
        CARTELLA_MODELLI / "modello_url.joblib",
    )
    info = {
        "creato_il": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": "PhiUSIIL Phishing URL Dataset (UCI id 967) + Tranco (posizioni 100.001-300.000)",
        "versione": "3.1 - dominio registrato + legittimi Tranco 100k-300k, soglia Sospetto al 4% (8 dicembre 2026)",
        "dati": info_dati,
        "divisione": "70/15/15 per gruppi di dominio registrato (GroupShuffleSplit)",
        "seed": SEED,
        "caratteristiche": CARATTERISTICHE_DOMINIO,
        "parametri_modello": modello.get_params(),
        "alberi_usati": int(modello.best_iteration_ or modello.n_estimators),
        "soglie": {"sospetto": soglia_sospetto, "pericoloso": soglia_pericoloso},
        "risultati_test": {
            "auc": auc,
            "soglia_sospetto": m_test,
            "soglia_pericoloso": m_test_pericoloso,
            "confronto_regressione_logistica": m_confronto,
        },
        "versioni": {
            "python": platform.python_version(), "lightgbm": lightgbm.__version__,
            "scikit-learn": sklearn.__version__, "pandas": pd.__version__, "numpy": np.__version__,
        },
    }
    with open(CARTELLA_MODELLI / "modello_url_info.json", "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2, ensure_ascii=False, default=float)
    print(f"  Modello salvato in {CARTELLA_MODELLI / 'modello_url.joblib'}")
    print(f"  Scheda informativa in {CARTELLA_MODELLI / 'modello_url_info.json'}")


if __name__ == "__main__":
    main()
