"""Valutazione del SISTEMA COMPLETO di URLearn sui messaggi italiani di test.

A differenza di ml/addestra_modello_testo.py (che misura solo il modello del testo), qui ogni
messaggio passa per l'analisi combinata, esattamente come sul sito: testo + link contenuti nel testo.
È la misura giusta per RNF-04 sui messaggi, e misura anche i tempi di risposta (RNF-01).

Esecuzione (servono entrambi i modelli addestrati):
    python -m ml.valuta_messaggi
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from backend.ml import analisi_combinata
from backend.ml.analizzatore_testo import carica_modello_testo
from backend.ml.analizzatore_url import carica_modello
from backend.ml.punteggio import SOGLIA_SOSPETTO
from backend.ml.regole_testo import estrai_link
from ml.carica_testi import NOME_TEST_V2, carica_test_italiano, cerca_test_v2, file_di_test



def titolo(testo):
    print("\n" + "=" * 70 + f"\n{testo}\n" + "=" * 70)


def misure(etichette, segnalati) -> dict:
    etichette, segnalati = np.asarray(etichette, bool), np.asarray(segnalati, bool)
    vp, fn = int((etichette & segnalati).sum()), int((etichette & ~segnalati).sum())
    fp, vn = int((~etichette & segnalati).sum()), int((~etichette & ~segnalati).sum())
    return {"recall": vp / max(vp + fn, 1), "fpr": fp / max(fp + vn, 1), "phishing": vp + fn, "legittimi": fp + vn,
            "veri_positivi": vp, "falsi_negativi": fn, "falsi_positivi": fp, "veri_negativi": vn}


def riga(nome, m):
    esito = "OK" if m["recall"] >= 0.90 and m["fpr"] <= 0.05 else "NON RAGGIUNTO"
    return (f"  {nome:28s} Recall {m['recall'] * 100:5.1f}% ({m['phishing']:2d} phishing) | "
            f"Falsi allarmi {m['fpr'] * 100:5.1f}% ({m['legittimi']:2d} legittimi) -> RNF-04: {esito}")


def valuta_file(percorso: Path) -> dict:
    titolo(f"SISTEMA COMPLETO su {percorso.name}")
    dati = carica_test_italiano(percorso)
    punteggi, tempi = [], []
    for testo in dati["testo"]:
        inizio = time.perf_counter()
        esito, _, _, _ = analisi_combinata.analizza_con_privacy(None, testo)  # come sul sito
        tempi.append(time.perf_counter() - inizio)
        punteggi.append(esito)
    dati["punteggio"] = [e["punteggio"] for e in punteggi]
    dati["solo_testo"] = [e["punteggio_testo"] for e in punteggi]
    dati["con_link"] = [len(estrai_link(t)) > 0 for t in dati["testo"]]
    dati["segnalato"] = dati["punteggio"] >= SOGLIA_SOSPETTO

    risultati = {
        "solo_testo": misure(dati["phishing"], dati["solo_testo"] >= SOGLIA_SOSPETTO),
        "sistema_completo": misure(dati["phishing"], dati["segnalato"]),
    }
    print(riga("Solo testo", risultati["solo_testo"]))
    print(riga("Sistema completo", risultati["sistema_completo"]))
    for nome, filtro in [("  - messaggi CON link", dati["con_link"]), ("  - messaggi SENZA link", ~dati["con_link"])]:
        if filtro.any():
            m = misure(dati.loc[filtro, "phishing"], dati.loc[filtro, "segnalato"])
            risultati[nome.strip(" -")] = m
            print(riga(nome, m))
    for tipo, parte in dati.groupby("tipo"):
        m = misure(parte["phishing"], parte["segnalato"])
        risultati[f"tipo {tipo}"] = m
        print(riga(f"  - tipo {tipo}", m))

    tempi_ms = np.array(tempi) * 1000
    risultati["tempi_ms"] = {"medio": float(tempi_ms.mean()), "p95": float(np.percentile(tempi_ms, 95)),
                             "massimo": float(tempi_ms.max())}
    print(f"\n  Tempo di analisi: medio {tempi_ms.mean():.0f} ms, 95° percentile {np.percentile(tempi_ms, 95):.0f} ms, "
          f"massimo {tempi_ms.max():.0f} ms  (RNF-01: entro 3000 ms)")

    errori = dati[dati["segnalato"] != dati["phishing"].astype(bool)]
    print(f"\n  Errori: {len(errori)}")
    for i, r in errori.iterrows():
        tipo_errore = "phishing SFUGGITO" if r["phishing"] else "FALSO ALLARME   "
        segnali = ", ".join(sorted({s["id"] for s in punteggi[i]["segnali"]})) or "nessuno"
        print(f"   {tipo_errore} {r['punteggio']:3d}  {r['testo'][:55].replace(chr(10), ' ')!r}")
        print(f"   {'':17s}      segnali: {segnali}")
    return risultati


def main():
    print("Caricamento dei modelli...")
    carica_modello()
    carica_modello_testo()
    rapporto = {"creato_il": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    for percorso in file_di_test():
        rapporto[percorso.name] = valuta_file(percorso)
    if cerca_test_v2() is None:
        print(f"\n(Test v2 non trovato in ml/dati_test: nessun file il cui nome inizia con '{NOME_TEST_V2}'. "
              "Per controllare: python -m ml.carica_testi)")
    data = datetime.now().strftime("%Y-%m-%d")
    destinazione = Path(f"ml/models/valutazione_messaggi_{data}.json")
    destinazione.write_text(json.dumps(rapporto, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nRapporto salvato in {destinazione}")


if __name__ == "__main__":
    main()
