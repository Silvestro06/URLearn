"""Analisi completa di un URL: modello sul nome del sito + regole sul resto dell'indirizzo."""
import os
from functools import lru_cache
from pathlib import Path

import joblib
import pandas as pd

from backend.ml.caratteristiche_url import CARATTERISTICHE_SI_NO, DESCRIZIONI, caratteristiche_dominio
from backend.ml.evidenzia_url import evidenziazioni_url
from backend.ml.punteggio import probabilita_a_punteggio, verdetto_da_punteggio
from backend.ml.regole_url import segnali_resto_url

PERCORSO_MODELLO = Path(os.getenv(
    "URLEARN_MODELLO_URL",
    Path(__file__).parent.parent.parent / "ml" / "models" / "modello_url.joblib",
))


class ModelloNonDisponibile(Exception):
    """Il file del modello non esiste: bisogna prima eseguire l'addestramento."""


@lru_cache(maxsize=1)
def carica_modello() -> dict:
    """Carica il modello UNA sola volta e lo tiene in memoria (lru_cache ricorda il risultato)."""
    if not PERCORSO_MODELLO.exists():
        raise ModelloNonDisponibile(
            f"Modello non trovato in {PERCORSO_MODELLO}. Esegui: python -m ml.addestra_modello_url"
        )
    return joblib.load(PERCORSO_MODELLO)


CONTRIBUTO_MINIMO = 0.10   # contributi più piccoli non vengono mostrati (sarebbero solo rumore)
FATTORI_MASSIMI = 4


def _valore_leggibile(nome: str, valore) -> str:
    if nome in CARATTERISTICHE_SI_NO:
        return "sì" if valore else "no"
    return f"{valore:.2f}" if isinstance(valore, float) and not float(valore).is_integer() else str(int(valore))


def fattori_modello(nomi: list[str], valori: dict, contributi) -> list[dict]:
    """Quali caratteristiche hanno spinto il modello verso 'phishing' o verso 'legittimo'.

    I contributi sono i valori SHAP calcolati da LightGBM: per ogni caratteristica dicono di quanto
    ha spostato la previsione rispetto alla media. Sono FEDELI al modello (RF-09): non sono una
    stima esterna, ma la scomposizione esatta del suo calcolo.
    """
    fattori = []
    for nome, contributo in zip(nomi, contributi):
        if abs(contributo) < CONTRIBUTO_MINIMO:
            continue
        forza = "forte" if abs(contributo) >= 1.0 else "medio" if abs(contributo) >= 0.4 else "debole"
        fattori.append({
            "caratteristica": nome,
            "descrizione": DESCRIZIONI[nome],
            "valore": _valore_leggibile(nome, valori[nome]),
            "effetto": "aumenta il rischio" if contributo > 0 else "riduce il rischio",
            "forza": forza,
            "contributo": round(float(contributo), 3),
        })
    fattori.sort(key=lambda f: abs(f["contributo"]), reverse=True)
    return fattori[:FATTORI_MASSIMI]


def analizza_url(url: str) -> dict:
    pacchetto = carica_modello()
    modello = pacchetto["modello"]

    riga = pd.DataFrame([caratteristiche_dominio(url)], columns=pacchetto["caratteristiche"])
    probabilita = float(modello.predict_proba(riga)[0, 1])
    punteggio_dominio = probabilita_a_punteggio(
        probabilita, pacchetto["soglia_sospetto"], pacchetto["soglia_pericoloso"]
    )

    # pred_contrib=True: LightGBM restituisce il contributo di ogni caratteristica (valori SHAP);
    # l'ultima colonna è il valore "di partenza" del modello, uguale per tutti.
    contributi = modello.predict(riga, pred_contrib=True)[0][:-1]
    fattori = fattori_modello(pacchetto["caratteristiche"], riga.iloc[0].to_dict(), contributi)

    segnali = segnali_resto_url(url)
    punti_regole = sum(s["punti"] for s in segnali)
    punteggio = min(100, round(punteggio_dominio + punti_regole))

    return {
        "punteggio": punteggio,
        "verdetto": verdetto_da_punteggio(punteggio),
        "probabilita_dominio": round(probabilita, 4),
        "punteggio_dominio": round(punteggio_dominio),
        "punti_regole": punti_regole,
        "segnali": segnali,
        "fattori_modello": fattori,
        "evidenziazioni": evidenziazioni_url(url, segnali, fattori),
    }
