"""Addestramento del modello che valuta il TESTO di email e SMS.

Come funziona:
  testo -> pulizia -> modello multilingue (già pronto) -> vettore di 384 numeri
        -> classificatore addestrato da noi (regressione logistica) -> probabilità di phishing

Esecuzione (dalla cartella principale del progetto, con .venv attivo):
    python -m ml.addestra_modello_testo

Produce:
    ml/models/modello_testo.joblib     -> il classificatore (NON va su GitHub)
    ml/models/modello_testo_info.json  -> dati, risultati, versioni (VA su GitHub: RNF-23)
"""
import hashlib
import json
import platform
import random
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sentence_transformers import SentenceTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline

from backend.ml.preparazione_testo import pulisci_testo
from backend.ml.punteggio import (
    SOGLIA_SOSPETTO, probabilita_a_punteggio, punteggio_con_regole, verdetto_da_punteggio,
)
from backend.ml.regole_testo import segnali_testo
from ml.carica_testi import carica_tutti

SEED = 42
FPR_SOSPETTO = 0.05
FPR_PERICOLOSO = 0.01
NOME_MODELLO_EMBEDDING = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

CARTELLA_MODELLI = Path("ml/models")
FILE_CACHE = Path("ml/datasets/cache_embedding_testi.joblib")
FILE_TEST_ITALIANO = Path("ml/dati_test/testi_italiani.csv")


def titolo(testo):
    print("\n" + "=" * 70 + f"\n{testo}\n" + "=" * 70)


# ------------------------------------------------------------------ Misure (come per gli URL)
def soglia_per_fpr(y, prob, fpr_massimo):
    return float(np.quantile(prob[y == 0], 1 - fpr_massimo, method="higher")) + 1e-9


def misure(y, prob, soglia):
    previsti = (prob >= soglia).astype(int)
    vn, fp, fn, vp = confusion_matrix(y, previsti, labels=[0, 1]).ravel()
    return {"recall": vp / max(vp + fn, 1), "fpr": fp / max(fp + vn, 1), "precisione": vp / max(vp + fp, 1),
            "veri_positivi": int(vp), "falsi_negativi": int(fn), "falsi_positivi": int(fp), "veri_negativi": int(vn)}


def riga(nome, m):
    return (f"  {nome:34s} Recall {m['recall'] * 100:5.1f}% | Falsi allarmi {m['fpr'] * 100:5.1f}% "
            f"| Precisione {m['precisione'] * 100:5.1f}%")


# ------------------------------------------------------------------ Embedding (con memoria su disco)
def embedding_con_cache(codificatore, testi: list[str]) -> np.ndarray:
    """Calcolare gli embedding richiede qualche minuto: li salviamo per i prossimi avvii."""
    impronta = hashlib.sha256("\x00".join(testi).encode("utf-8")).hexdigest()
    if FILE_CACHE.exists():
        salvato = joblib.load(FILE_CACHE)
        if salvato["impronta"] == impronta:
            print("  Embedding letti dalla cache (calcolati in un avvio precedente).")
            return salvato["vettori"]
    print(f"  Calcolo degli embedding per {len(testi):,} testi (qualche minuto, solo la prima volta)...")
    vettori = codificatore.encode(testi, batch_size=64, show_progress_bar=True,
                                  normalize_embeddings=True, convert_to_numpy=True)
    joblib.dump({"impronta": impronta, "vettori": vettori}, FILE_CACHE)
    return vettori


def pesi_bilanciati(parte: pd.DataFrame) -> np.ndarray:
    """Ogni combinazione (fonte, classe) pesa allo stesso modo: nessuna fonte domina le altre."""
    gruppi = parte["fonte"] + "|" + parte["phishing"].astype(str)
    conteggi = gruppi.map(gruppi.value_counts())
    pesi = 1.0 / conteggi.to_numpy()
    return pesi * len(pesi) / pesi.sum()


# ------------------------------------------------------------------ Programma principale
def main():
    random.seed(SEED)
    np.random.seed(SEED)

    titolo("1. DATI")
    dati = carica_tutti()
    dati["pulito"] = dati["testo"].map(pulisci_testo)
    dati = dati[dati["pulito"].str.len() >= 10].drop_duplicates(subset="pulito").reset_index(drop=True)
    print(dati.groupby(["fonte", "phishing"]).size().unstack().rename(columns={0: "legittimi", 1: "phishing/spam"})
          .to_string())

    titolo("2. DIVISIONE 70 / 15 / 15 (stessa proporzione di fonti e classi in ogni parte)")
    strato = dati["fonte"] + "|" + dati["phishing"].astype(str)
    idx_train, idx_resto = train_test_split(dati.index, test_size=0.30, random_state=SEED, stratify=strato)
    idx_val, idx_test = train_test_split(idx_resto, test_size=0.50, random_state=SEED, stratify=strato[idx_resto])
    parti = {"addestramento": dati.loc[idx_train], "validazione": dati.loc[idx_val], "test": dati.loc[idx_test]}
    for nome, parte in parti.items():
        print(f"  {nome:14s}: {len(parte):6,} testi ({parte['phishing'].mean() * 100:4.1f}% phishing/spam)")
    y = {nome: p["phishing"].to_numpy() for nome, p in parti.items()}

    titolo("3. MODELLO DI CONFRONTO: TF-IDF + regressione logistica (conosce solo le PAROLE)")
    confronto = make_pipeline(
        TfidfVectorizer(min_df=3, max_features=50_000, ngram_range=(1, 2), sublinear_tf=True),
        LogisticRegression(max_iter=2000, class_weight="balanced", random_state=SEED),
    )
    confronto.fit(parti["addestramento"]["pulito"], y["addestramento"])
    soglia_confronto = soglia_per_fpr(y["validazione"], confronto.predict_proba(parti["validazione"]["pulito"])[:, 1],
                                      FPR_SOSPETTO)
    m_confronto = misure(y["test"], confronto.predict_proba(parti["test"]["pulito"])[:, 1], soglia_confronto)
    print(riga("TF-IDF (test, inglese)", m_confronto))

    titolo("4. MODELLO PRINCIPALE: embedding multilingue + regressione logistica")
    print("  Caricamento del modello multilingue...")
    codificatore = SentenceTransformer(NOME_MODELLO_EMBEDDING)
    tutti_vettori = embedding_con_cache(codificatore, dati["pulito"].tolist())
    X = {nome: tutti_vettori[p.index.to_numpy()] for nome, p in parti.items()}

    classificatore = LogisticRegression(C=1.0, max_iter=3000, random_state=SEED)
    classificatore.fit(X["addestramento"], y["addestramento"], sample_weight=pesi_bilanciati(parti["addestramento"]))
    prob_val = classificatore.predict_proba(X["validazione"])[:, 1]
    soglia_sospetto = soglia_per_fpr(y["validazione"], prob_val, FPR_SOSPETTO)
    soglia_pericoloso = max(soglia_per_fpr(y["validazione"], prob_val, FPR_PERICOLOSO), soglia_sospetto)
    print(f"  Soglia 'Sospetto':   probabilità >= {soglia_sospetto:.3f}")
    print(f"  Soglia 'Pericoloso': probabilità >= {soglia_pericoloso:.3f}")

    titolo("5. RISULTATI SUL TEST (inglese, dati mai visti)")
    prob_test = classificatore.predict_proba(X["test"])[:, 1]
    m_test = misure(y["test"], prob_test, soglia_sospetto)
    print(riga("Embedding, soglia Sospetto", m_test))
    print(riga("Embedding, soglia Pericoloso", misure(y["test"], prob_test, soglia_pericoloso)))
    print(f"  AUC: {roc_auc_score(y['test'], prob_test):.3f}")
    print("\n  Per fonte (soglia Sospetto):")
    risultati_fonti = {}
    for fonte, sotto in parti["test"].groupby("fonte"):
        posizioni = parti["test"].index.get_indexer(sotto.index)
        m = misure(sotto["phishing"].to_numpy(), prob_test[posizioni], soglia_sospetto)
        risultati_fonti[fonte] = m
        print(riga(fonte[:34], m))

    titolo("6. LA PROVA DECISIVA: 42 messaggi in ITALIANO, scritti a mano e mai visti")
    italiano = pd.read_csv(FILE_TEST_ITALIANO)
    italiano["pulito"] = italiano["testo"].map(pulisci_testo)
    y_ita = italiano["phishing"].to_numpy()
    vettori_ita = codificatore.encode(italiano["pulito"].tolist(), normalize_embeddings=True, convert_to_numpy=True)
    prob_ita = classificatore.predict_proba(vettori_ita)[:, 1]
    prob_ita_tfidf = confronto.predict_proba(italiano["pulito"])[:, 1]

    punteggi_modello = [probabilita_a_punteggio(p, soglia_sospetto, soglia_pericoloso) for p in prob_ita]
    punteggi_completi = [punteggio_con_regole(pm, segnali_testo(t)) for pm, t in zip(punteggi_modello, italiano["testo"])]
    segnalato_modello = np.array([p >= SOGLIA_SOSPETTO for p in punteggi_modello]).astype(float)
    segnalato_completo = np.array([p >= SOGLIA_SOSPETTO for p in punteggi_completi]).astype(float)

    m_ita_tfidf = misure(y_ita, prob_ita_tfidf, soglia_confronto)
    m_ita_modello = misure(y_ita, segnalato_modello, 0.5)
    m_ita_completo = misure(y_ita, segnalato_completo, 0.5)
    print(riga("TF-IDF (confronto)", m_ita_tfidf))
    print(riga("Embedding (solo modello)", m_ita_modello))
    print(riga("Embedding + regole sul testo", m_ita_completo))

    print("\n  Dettaglio (E = etichetta vera: P phishing / L legittimo; punteggio modello -> con regole):")
    for etichetta, pm, pc, testo in zip(y_ita, punteggi_modello, punteggi_completi, italiano["testo"]):
        errore = "  <-- ERRORE" if (pc >= SOGLIA_SOSPETTO) != bool(etichetta) else ""
        print(f"  {'P' if etichetta else 'L'}  {round(pm):3d} -> {pc:3d} {verdetto_da_punteggio(pc):10s} "
              f"{testo[:60].replace(chr(10), ' ')}{errore}")

    titolo("7. SALVATAGGIO")
    CARTELLA_MODELLI.mkdir(parents=True, exist_ok=True)
    joblib.dump({"classificatore": classificatore, "nome_modello_embedding": NOME_MODELLO_EMBEDDING,
                 "soglia_sospetto": soglia_sospetto, "soglia_pericoloso": soglia_pericoloso},
                CARTELLA_MODELLI / "modello_testo.joblib")
    info = {
        "creato_il": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": {
            "email": "Zenodo 8339691 (Champa et al., 2024), file Nazario_5.csv e Nigerian_5.csv, CC BY 4.0",
            "sms": "UCI SMS Spam Collection (id 228)",
            "test_italiano": str(FILE_TEST_ITALIANO),
        },
        "testi_per_fonte": {
            f"{fonte} | {'phishing/spam' if classe else 'legittimi'}": int(quanti)
            for (fonte, classe), quanti in dati.groupby(["fonte", "phishing"]).size().items()
        },
        "seed": SEED,
        "modello_embedding": NOME_MODELLO_EMBEDDING,
        "classificatore": "LogisticRegression(C=1.0), pesi bilanciati per fonte e classe",
        "soglie": {"sospetto": soglia_sospetto, "pericoloso": soglia_pericoloso},
        "risultati_test_inglese": {"embedding": m_test, "per_fonte": risultati_fonti, "tfidf": m_confronto},
        "risultati_test_italiano": {"tfidf": m_ita_tfidf, "embedding": m_ita_modello,
                                    "embedding_piu_regole": m_ita_completo},
        "versioni": {"python": platform.python_version(), "scikit-learn": sklearn.__version__,
                     "pandas": pd.__version__, "numpy": np.__version__},
    }
    with open(CARTELLA_MODELLI / "modello_testo_info.json", "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2, ensure_ascii=False, default=float)
    print(f"  Modello salvato in {CARTELLA_MODELLI / 'modello_testo.joblib'}")
    print(f"  Scheda informativa in {CARTELLA_MODELLI / 'modello_testo_info.json'}")


if __name__ == "__main__":
    main()
