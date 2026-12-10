"""Addestramento del modello che valuta il TESTO di email e SMS.

Come funziona:
  testo -> pulizia -> modello multilingue (già pronto) -> vettore di 384 numeri
        -> classificatore addestrato da noi (regressione logistica) -> probabilità di phishing

Esecuzione (dalla cartella principale del progetto, con .venv attivo):
    python -m ml.addestra_modello_testo                    (il modello che usa URLearn)
    python -m ml.addestra_modello_testo --con-notifiche    (ripete l'esperimento scartato del 10 dicembre)

Produce:
    ml/models/modello_testo.joblib     -> il classificatore (NON va su GitHub)
    ml/models/modello_testo_info.json  -> dati, risultati, versioni (VA su GitHub: RNF-23)
"""
import argparse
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
from ml.carica_testi import carica_test_italiano, carica_tutti, cerca_test_v3, file_di_test

SEED = 42
FPR_SOSPETTO = 0.05
FPR_PERICOLOSO = 0.01
NOME_MODELLO_EMBEDDING = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

CARTELLA_MODELLI = Path("ml/models")
FILE_CACHE = Path("ml/datasets/cache_embedding_testi.joblib")
# Test in italiano (vedi ml/carica_testi.py): v1 scritto da Claude e v2 raccolto dal team, entrambi usati
# per lo SVILUPPO. Il test FINALE v3 qui NON si usa: si controlla solo che non abbia "quasi gemelli"
# nei dati di addestramento.
SOMIGLIANZA_SOSPETTA = 0.90  # se un testo di addestramento è così simile a uno di test, lo segnaliamo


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


# ------------------------------------------------------------------ Prova sui testi italiani
def prova_italiano(numero, file_test, codificatore, classificatore, confronto,
                   soglia_sospetto, soglia_pericoloso, soglia_confronto, dati, tutti_vettori):
    titolo(f"{numero}. PROVA IN ITALIANO: {file_test.name} (messaggi mai visti)")
    italiano = carica_test_italiano(file_test)  # accetta anche i CSV di Excel con ";"
    if italiano.empty:
        print("  File vuoto: nessuna prova.")
        return {}
    italiano["pulito"] = italiano["testo"].astype(str).map(pulisci_testo)
    y_ita = italiano["phishing"].to_numpy()
    vettori_ita = codificatore.encode(italiano["pulito"].tolist(), normalize_embeddings=True, convert_to_numpy=True)

    # Controllo anti-contaminazione: nessun testo di addestramento deve essere quasi identico a uno di test
    somiglianze = vettori_ita @ tutti_vettori.T
    massime = somiglianze.max(axis=1)
    sospetti = np.where(massime >= SOMIGLIANZA_SOSPETTA)[0]
    print(f"  Controllo contaminazione: {len(sospetti)} messaggi di test con un 'quasi gemello' nei dati "
          f"di addestramento (somiglianza >= {SOMIGLIANZA_SOSPETTA})")
    for i in sospetti:
        gemello = dati["pulito"].iloc[int(somiglianze[i].argmax())]
        print(f"    {massime[i]:.2f}  TEST: {italiano['testo'].iloc[i][:45]!r}  ~  ADDESTR.: {gemello[:45]!r}")

    prob_ita = classificatore.predict_proba(vettori_ita)[:, 1]
    prob_ita_tfidf = confronto.predict_proba(italiano["pulito"])[:, 1]
    punteggi_modello = [probabilita_a_punteggio(p, soglia_sospetto, soglia_pericoloso) for p in prob_ita]
    punteggi_completi = [punteggio_con_regole(pm, segnali_testo(t)) for pm, t in zip(punteggi_modello, italiano["testo"])]
    segnalato_modello = np.array([p >= SOGLIA_SOSPETTO for p in punteggi_modello]).astype(float)
    segnalato_completo = np.array([p >= SOGLIA_SOSPETTO for p in punteggi_completi]).astype(float)

    risultati = {
        "tfidf": misure(y_ita, prob_ita_tfidf, soglia_confronto),
        "embedding": misure(y_ita, segnalato_modello, 0.5),
        "embedding_piu_regole": misure(y_ita, segnalato_completo, 0.5),
        "contaminazione_sospetta": int(len(sospetti)),
    }
    print()
    print(riga("TF-IDF (confronto)", risultati["tfidf"]))
    print(riga("Embedding (solo modello)", risultati["embedding"]))
    print(riga("Embedding + regole sul testo", risultati["embedding_piu_regole"]))

    print("\n  Dettaglio (P = phishing, L = legittimo; punteggio modello -> con regole):")
    for etichetta, pm, pc, testo in zip(y_ita, punteggi_modello, punteggi_completi, italiano["testo"]):
        errore = "  <-- ERRORE" if (pc >= SOGLIA_SOSPETTO) != bool(etichetta) else ""
        print(f"  {'P' if etichetta else 'L'}  {round(pm):3d} -> {pc:3d} {verdetto_da_punteggio(pc):10s} "
              f"{str(testo)[:60].replace(chr(10), ' ')}{errore}")
    return risultati


def controlla_gemelli_test_finale(codificatore, tutti_vettori) -> int | None:
    """Il test FINALE (v3) qui NON si usa per misurare: nessuna previsione, nessun risultato.

    Controlliamo solo se nei dati di addestramento ci sono "quasi gemelli" dei suoi messaggi
    (può succedere con le notifiche brevi e tutte simili, come i codici di verifica): se ci fossero,
    il risultato finale sembrerebbe migliore di quanto è davvero.
    """
    percorso = cerca_test_v3()
    if percorso is None:
        return None
    finale = carica_test_italiano(percorso)
    vettori = codificatore.encode(finale["testo"].map(pulisci_testo).tolist(),
                                  normalize_embeddings=True, convert_to_numpy=True)
    massime = (vettori @ tutti_vettori.T).max(axis=1)
    righe = finale.loc[massime >= SOMIGLIANZA_SOSPETTA, "riga"].tolist()
    titolo("CONTROLLO DEL TEST FINALE v3 (nessun risultato: solo i quasi gemelli)")
    print(f"  {len(righe)} messaggi su {len(finale)} hanno un 'quasi gemello' nei dati di addestramento "
          f"(somiglianza >= {SOMIGLIANZA_SOSPETTA})" + (f": righe {righe}" if righe else ""))
    return len(righe)


# ------------------------------------------------------------------ Programma principale
def main():
    argomenti = argparse.ArgumentParser(description="Addestramento del modello del testo")
    argomenti.add_argument("--con-notifiche", action="store_true",
                           help="aggiunge le notifiche sintetiche del 2° giro (esperimento scartato)")
    scelte = argomenti.parse_args()
    random.seed(SEED)
    np.random.seed(SEED)

    titolo("1. DATI")
    dati = carica_tutti(con_notifiche=scelte.con_notifiche)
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

    risultati_italiano = {}
    for numero, file_test in enumerate(file_di_test(), start=6):
        risultati_italiano[file_test.name] = prova_italiano(
            numero, file_test, codificatore, classificatore, confronto,
            soglia_sospetto, soglia_pericoloso, soglia_confronto, dati, tutti_vettori,
        )
    gemelli_finale = controlla_gemelli_test_finale(codificatore, tutti_vettori)

    titolo("SALVATAGGIO")
    CARTELLA_MODELLI.mkdir(parents=True, exist_ok=True)
    joblib.dump({"classificatore": classificatore, "nome_modello_embedding": NOME_MODELLO_EMBEDDING,
                 "soglia_sospetto": soglia_sospetto, "soglia_pericoloso": soglia_pericoloso},
                CARTELLA_MODELLI / "modello_testo.joblib")
    info = {
        "creato_il": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": {
            "email": "Zenodo 8339691 (Champa et al., 2024), file Nazario_5.csv e Nigerian_5.csv, CC BY 4.0",
            "sms": "UCI SMS Spam Collection (id 228)",
            "sintetici": "ml/datasets/testi_sintetici.csv, generati con qwen2.5:7b (ml/genera_testi_sintetici.py)",
            "notifiche": ("ml/datasets/notifiche_sintetiche.csv (ml/genera_notifiche.py): "
                          + ("USATE (esperimento)" if scelte.con_notifiche else "NON usate: esperimento scartato")),
            "test_italiano": [str(f) for f in file_di_test()],
            "test_finale_quasi_gemelli": gemelli_finale,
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
        "risultati_test_italiano": risultati_italiano,
        "versioni": {"python": platform.python_version(), "scikit-learn": sklearn.__version__,
                     "pandas": pd.__version__, "numpy": np.__version__},
    }
    with open(CARTELLA_MODELLI / "modello_testo_info.json", "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2, ensure_ascii=False, default=float)
    print(f"  Modello salvato in {CARTELLA_MODELLI / 'modello_testo.joblib'}")
    print(f"  Scheda informativa in {CARTELLA_MODELLI / 'modello_testo_info.json'}")


if __name__ == "__main__":
    main()
