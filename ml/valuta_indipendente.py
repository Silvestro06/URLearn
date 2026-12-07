"""Test INDIPENDENTE del sistema completo per gli URL (modello sul nome del sito + regole).

Usa dati che il modello non ha MAI visto e che vengono da fonti diverse dal dataset di addestramento:
  - phishing:  feed OpenPhish scaricato a dicembre 2026 (più recente del dataset: test temporale, RNF-05)
  - legittimi: siti della classifica Tranco (home page, con sottodomini, con percorsi)
               + URL scritti a mano (ml/dati_test/legittimi_curati.txt)

Esecuzione:
    python -m ml.valuta_indipendente                                  (tutti i feed, seme 42)
    python -m ml.valuta_indipendente --feed openphish_2026-12-07.txt --seed 7 --tranco-id 8PN5V

Con --feed si usa UN solo feed, togliendo i siti già presenti nei feed precedenti:
serve per verificare le modifiche su dati davvero NUOVI.
"""
import argparse
import json
import random
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from backend.ml.analizzatore_url import analizza_url
from backend.ml.caratteristiche_url import host_normalizzato
from backend.ml.punteggio import SOGLIA_PERICOLOSO, SOGLIA_SOSPETTO

SEED_PREDEFINITO = 42
QUANTI_PER_GRUPPO = 3000          # quanti siti legittimi prendere da ciascun gruppo Tranco
POSIZIONE_MASSIMA_TRANCO = 100_000  # solo i siti più visitati: quasi certamente legittimi

CARTELLA_DATI = Path("ml/datasets")
CARTELLA_TEST = Path("ml/dati_test")
FILE_ADDESTRAMENTO = CARTELLA_DATI / "PhiUSIIL_Phishing_URL_Dataset.csv"

# Sottodomini che una persona può davvero incollare (mail.google.com, servizi.inps.it...).
# Escludiamo quelli tecnici (server DNS, reti di distribuzione, indirizzi interni), che nessuno
# riceve in un messaggio. Elenco deciso PRIMA di eseguire la versione 2 del test.
SOTTODOMINI_PER_UTENTI = {
    "mail", "webmail", "account", "accounts", "login", "my", "shop", "store", "support", "help",
    "docs", "blog", "news", "app", "web", "portal", "portale", "servizi", "areaclienti", "clienti",
    "online", "m", "en", "it", "de", "fr", "es", "secure", "community", "forum", "learn", "elearning",
    "drive", "music", "maps", "translate", "photos", "calendar", "id", "signin", "auth", "pay",
    "checkout", "booking", "careers", "jobs", "developer", "developers", "status", "events", "edu",
}


def titolo(testo):
    print("\n" + "=" * 70 + f"\n{testo}\n" + "=" * 70)


def leggi_righe(percorso: Path) -> list[str]:
    righe = percorso.read_text(encoding="utf-8").splitlines()
    return [r.strip() for r in righe if r.strip() and not r.startswith("#")]


def leggi_tranco(nome_file: str) -> list[str]:
    tabella = pd.read_csv(CARTELLA_DATI / nome_file, header=None, names=["posizione", "dominio"])
    tabella = tabella[tabella["posizione"] <= POSIZIONE_MASSIMA_TRANCO]
    return tabella["dominio"].astype(str).tolist()


def leggi_phishing(feed: str | None) -> list[str]:
    tutti = sorted(CARTELLA_DATI.glob("openphish_*.txt"))
    if feed is None:
        return [url for file in tutti for url in leggi_righe(file)]
    scelto = CARTELLA_DATI / feed
    if not scelto.exists():
        raise SystemExit(f"File {scelto} non trovato.")
    gia_visti = {host_normalizzato(u) for file in tutti if file != scelto for u in leggi_righe(file)}
    nuovi = [u for u in leggi_righe(scelto) if host_normalizzato(u) not in gia_visti]
    print(f"Feed {feed}: {len(nuovi)} URL con siti mai visti nei feed precedenti")
    return nuovi


def prepara_dati(generatore: random.Random, feed: str | None) -> pd.DataFrame:
    righe = []

    # --- Phishing recenti (OpenPhish)
    for url in leggi_phishing(feed):
        righe.append({"url": url, "phishing": 1, "gruppo": "phishing OpenPhish"})

    # --- Legittimi 1: home page dei siti più visitati
    domini = leggi_tranco("tranco_domini.csv")
    for dominio in generatore.sample(domini, min(QUANTI_PER_GRUPPO, len(domini))):
        righe.append({"url": f"https://{dominio}/", "phishing": 0, "gruppo": "legittimi: home page"})

    # --- Legittimi 2: siti con sottodomini (es. mail.google.com)
    con_sottodomini = [
        d for d in leggi_tranco("tranco_sottodomini.csv")
        if d.count(".") >= 2 and d.split(".")[0] in SOTTODOMINI_PER_UTENTI
    ]
    for host in generatore.sample(con_sottodomini, min(QUANTI_PER_GRUPPO, len(con_sottodomini))):
        righe.append({"url": f"https://{host}/", "phishing": 0, "gruppo": "legittimi: con sottodominio"})

    # --- Legittimi 3: domini veri + percorsi tipici (semi-sintetici)
    percorsi = leggi_righe(CARTELLA_TEST / "percorsi_comuni.txt")
    for dominio in generatore.sample(domini, min(QUANTI_PER_GRUPPO, len(domini))):
        righe.append({"url": f"https://www.{dominio}{generatore.choice(percorsi)}",
                      "phishing": 0, "gruppo": "legittimi: con percorso"})

    # --- Legittimi 4: URL scritti a mano
    for url in leggi_righe(CARTELLA_TEST / "legittimi_curati.txt"):
        righe.append({"url": url, "phishing": 0, "gruppo": "legittimi: scritti a mano"})

    dati = pd.DataFrame(righe).drop_duplicates(subset="url")
    dati["host"] = dati["url"].map(host_normalizzato)
    return dati[dati["host"] != ""]


def rimuovi_siti_gia_visti(dati: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Indipendenza: togliamo ogni sito che compare nel dataset di addestramento."""
    visti = set(pd.read_csv(FILE_ADDESTRAMENTO, usecols=["URL"])["URL"].map(host_normalizzato))
    gia_visti = dati["host"].isin(visti)
    return dati[~gia_visti].reset_index(drop=True), int(gia_visti.sum())


def percentuale(valore) -> str:
    return f"{valore * 100:5.1f}%"


def main():
    argomenti = argparse.ArgumentParser(description="Test indipendente del sistema per gli URL")
    argomenti.add_argument("--feed", help="usa solo questo file OpenPhish (es. openphish_2026-12-07.txt)")
    argomenti.add_argument("--seed", type=int, default=SEED_PREDEFINITO, help="seme per scegliere i siti legittimi")
    argomenti.add_argument("--tranco-id", default="", help="identificativo della lista Tranco usata")
    scelte = argomenti.parse_args()
    np.random.seed(scelte.seed)
    generatore = random.Random(scelte.seed)

    titolo("1. DATI DEL TEST INDIPENDENTE")
    dati = prepara_dati(generatore, scelte.feed)
    dati, gia_visti = rimuovi_siti_gia_visti(dati)
    print(f"Siti rimossi perché presenti nel dataset di addestramento: {gia_visti}")
    print(dati["gruppo"].value_counts().to_string())
    if dati["phishing"].sum() == 0:
        raise SystemExit("Nessun URL di phishing trovato: hai salvato il file ml/datasets/openphish_AAAA-MM-GG.txt?")

    titolo("2. ANALISI (può richiedere qualche minuto)")
    esiti = [analizza_url(u) for u in dati["url"]]
    dati["punteggio"] = [e["punteggio"] for e in esiti]
    dati["punteggio_solo_modello"] = [e["punteggio_dominio"] for e in esiti]
    dati["segnali"] = [", ".join(s["id"] for s in e["segnali"]) for e in esiti]
    print("Fatto.")

    titolo("3. RISULTATI PER GRUPPO (segnalato = punteggio >= 40, cioè 'Sospetto' o 'Pericoloso')")
    print(f"{'gruppo':32s} {'quanti':>7s} | {'solo modello':>12s} | {'modello+regole':>14s} | {'Pericoloso':>10s}")
    risultati_gruppi = {}
    for gruppo, parte in dati.groupby("gruppo"):
        solo = (parte["punteggio_solo_modello"] >= SOGLIA_SOSPETTO).mean()
        completo = (parte["punteggio"] >= SOGLIA_SOSPETTO).mean()
        pericoloso = (parte["punteggio"] >= SOGLIA_PERICOLOSO).mean()
        risultati_gruppi[gruppo] = {"quanti": len(parte), "segnalati_solo_modello": solo,
                                    "segnalati_completo": completo, "pericolosi": pericoloso}
        print(f"{gruppo:32s} {len(parte):7,} | {percentuale(solo):>12s} | {percentuale(completo):>14s} | "
              f"{percentuale(pericoloso):>10s}")
    print("\n  Per il phishing la percentuale è la RECALL (più alta è meglio).")
    print("  Per i legittimi la percentuale è il TASSO DI FALSI ALLARMI (più bassa è meglio).")

    titolo("4. CONFRONTO CON L'OBIETTIVO RNF-04 (Recall >= 90%, falsi allarmi <= 5%)")
    phishing = dati[dati["phishing"] == 1]
    legittimi = dati[dati["phishing"] == 0]
    recall = (phishing["punteggio"] >= SOGLIA_SOSPETTO).mean()
    fpr = (legittimi["punteggio"] >= SOGLIA_SOSPETTO).mean()
    print(f"  Recall complessiva:            {percentuale(recall)}  {'OK' if recall >= 0.90 else 'NON RAGGIUNTO'}")
    print(f"  Falsi allarmi complessivi:     {percentuale(fpr)}  {'OK' if fpr <= 0.05 else 'NON RAGGIUNTO'}")

    titolo("5. ESEMPI DI ERRORI (da leggere con attenzione!)")
    sfuggiti = phishing[phishing["punteggio"] < SOGLIA_SOSPETTO]
    print(f"\n--- Phishing NON scoperti: {len(sfuggiti)} (ecco i 15 con punteggio più basso) ---")
    for _, r in sfuggiti.nsmallest(15, "punteggio").iterrows():
        print(f"  {r['punteggio']:3d}  {r['url'][:90]}")
    falsi_allarmi = legittimi[legittimi["punteggio"] >= SOGLIA_SOSPETTO]
    print(f"\n--- Legittimi segnalati per errore: {len(falsi_allarmi)} (ecco i 20 con punteggio più alto) ---")
    for _, r in falsi_allarmi.nlargest(20, "punteggio").iterrows():
        print(f"  {r['punteggio']:3d}  [{r['segnali'] or 'solo modello'}]  {r['url'][:80]}")

    titolo("6. SALVATAGGIO")
    rapporto = {
        "creato_il": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seed": scelte.seed,
        "tranco_id": scelte.tranco_id,
        "file_phishing": [scelte.feed] if scelte.feed else [f.name for f in sorted(CARTELLA_DATI.glob("openphish_*.txt"))],
        "siti_rimossi_perche_gia_visti": gia_visti,
        "gruppi": risultati_gruppi,
        "recall_complessiva": recall,
        "falsi_allarmi_complessivi": fpr,
    }
    data = datetime.now().strftime("%Y-%m-%d")
    destinazione = Path(f"ml/models/valutazione_indipendente_url_{data}_seed{scelte.seed}.json")
    destinazione.write_text(json.dumps(rapporto, indent=2, ensure_ascii=False, default=float), encoding="utf-8")
    dati.to_csv("ml/datasets/valutazione_indipendente_dettaglio.csv", index=False)
    print(f"  Rapporto: {destinazione}")
    print("  Dettaglio di ogni URL: ml/datasets/valutazione_indipendente_dettaglio.csv")


if __name__ == "__main__":
    main()
