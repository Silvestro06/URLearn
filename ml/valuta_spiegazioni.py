"""Valutazione della spiegazione dell'assistente IA sui messaggi di test.

Misura: quante spiegazioni scrive l'assistente e quante il testo automatico (RNF-18), i tempi
(RNF-02: entro 10 secondi), la FEDELTÀ, cioè la quota di frasi dell'LLM che superano il controllo (RNF-06),
e i motivi più frequenti per cui le frasi vengono scartate.

Esecuzione (Ollama deve essere acceso):
    python -m ml.valuta_spiegazioni                      (un messaggio alla volta)
    python -m ml.valuta_spiegazioni --contemporanei 10   (10 richieste INSIEME: prova di RNF-03)
    python -m ml.valuta_spiegazioni --finale             (aggiunge il test FINALE v3, a sviluppo concluso)
"""
import argparse
import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from backend.ml import analisi_combinata
from backend.ml.analizzatore_testo import carica_modello_testo
from backend.ml.analizzatore_url import carica_modello
from backend.ml.spiegazione_llm import FONTE_LLM, MODELLO_LLM, TEMPO_MASSIMO, genera_spiegazione, riscalda_llm
from ml.carica_testi import carica_test_italiano, file_di_test, registra_uso_test_finale

def spiega(testo: str) -> dict:
    esito, _, _, _ = analisi_combinata.analizza_con_privacy(None, testo)
    inizio = time.perf_counter()
    risultato = genera_spiegazione(esito)
    risultato["secondi_totali"] = time.perf_counter() - inizio
    risultato["verdetto"] = esito["verdetto"]
    return risultato


def main():
    argomenti = argparse.ArgumentParser(description="Valutazione della spiegazione dell'assistente")
    argomenti.add_argument("--contemporanei", type=int, default=1, help="quante richieste mandare insieme")
    argomenti.add_argument("--finale", action="store_true", help="aggiunge il test FINALE v3 (a sviluppo concluso)")
    scelte = argomenti.parse_args()

    print("Caricamento dei modelli e riscaldamento dell'assistente...")
    carica_modello()
    carica_modello_testo()
    riscalda_llm()
    if scelte.finale:  # annotiamo l'uso del test finale solo ora che tutto è pronto
        prima_volta = registra_uso_test_finale()
        if prima_volta:
            print(f"Nota: il test finale era già stato usato il {prima_volta}.")

    testi = pd.concat([carica_test_italiano(f) for f in file_di_test(finale=scelte.finale)], ignore_index=True)
    if scelte.contemporanei > 1:
        testi = testi.head(scelte.contemporanei)
        print(f"\nInvio di {len(testi)} richieste CONTEMPORANEAMENTE...")
        with ThreadPoolExecutor(max_workers=scelte.contemporanei) as esecutore:
            risultati = list(esecutore.map(spiega, testi["testo"]))
    else:
        print(f"\nSpiegazione di {len(testi)} messaggi, uno alla volta (circa {len(testi) * 4 // 60 + 1} minuti)...")
        risultati = [spiega(t) for t in testi["testo"]]

    secondi = np.array([r["secondi_totali"] for r in risultati])
    dall_assistente = [r for r in risultati if r["fonte"] == FONTE_LLM]
    proposte = sum(t.get("proposte", 0) for r in risultati for t in r["tentativi"])
    valide = sum(t.get("valide", 0) for r in risultati for t in r["tentativi"])
    motivi = Counter(s["motivo"].split(":")[0] for r in risultati for t in r["tentativi"] for s in t.get("scartate", []))
    errori = Counter(t["errore"].split(":")[0] for r in risultati for t in r["tentativi"] if "errore" in t)
    motivi_riserva = Counter((r["motivo_riserva"] or "").split(":")[0] for r in risultati if r["fonte"] != FONTE_LLM)

    print("\n" + "=" * 70 + f"\nRISULTATI ({MODELLO_LLM}, tempo massimo {TEMPO_MASSIMO:.0f} s)\n" + "=" * 70)
    print(f"  Spiegazioni dell'assistente IA:   {len(dall_assistente)}/{len(risultati)} "
          f"({len(dall_assistente) / len(risultati) * 100:.0f}%)")
    print(f"  Spiegazioni automatiche (riserva): {len(risultati) - len(dall_assistente)}")
    print(f"  Tempo: medio {secondi.mean():.1f} s, 95° percentile {np.percentile(secondi, 95):.1f} s, "
          f"massimo {secondi.max():.1f} s  -> entro 10 s: {(secondi <= 10).mean() * 100:.0f}% (RNF-02)")
    if proposte:
        print(f"  FEDELTÀ: {valide}/{proposte} frasi proposte hanno superato il controllo ({valide / proposte * 100:.0f}%) (RNF-06)")
    if motivi:
        print("  Motivi di scarto più frequenti:")
        for motivo, quanti in motivi.most_common(6):
            print(f"     {quanti:3d}  {motivo}")
    if errori:
        print("  Errori di comunicazione con l'assistente:")
        for errore, quanti in errori.most_common():
            print(f"     {quanti:3d}  {errore}")
    if motivi_riserva:
        print("  Perché si è usato il testo automatico:")
        for motivo, quanti in motivi_riserva.most_common():
            print(f"     {quanti:3d}  {motivo}")
        illeggibile = next((t["risposta"] for r in risultati for t in r["tentativi"] if "risposta" in t), None)
        if illeggibile:
            print(f"  Esempio di risposta non leggibile: {illeggibile[:200]!r}")

    if scelte.contemporanei == 1:
        print("\n" + "=" * 70 + "\nALCUNI ESEMPI (leggili: sono chiari? sono veri?)\n" + "=" * 70)
        for indice in list(range(0, len(testi), max(len(testi) // 6, 1)))[:6]:
            r = risultati[indice]
            print(f"\n> {testi['testo'].iloc[indice][:90]!r}")
            print(f"  Verdetto: {r['verdetto']} | fonte: {r['fonte']} | {r['secondi_totali']:.1f} s")
            print("  " + " ".join(r["frasi"]))
            print(f"  Consiglio: {r['consiglio']}")
            for t in r["tentativi"]:
                for s in t.get("scartate", []):
                    print(f"  (scartata: {s['testo'][:70]!r} -> {s['motivo']})")

    rapporto = {
        "creato_il": datetime.now().isoformat(timespec="seconds"), "modello_llm": MODELLO_LLM,
        "tempo_massimo_s": TEMPO_MASSIMO, "contemporanei": scelte.contemporanei, "messaggi": len(risultati),
        "spiegazioni_assistente": len(dall_assistente),
        "tempi_s": {"medio": float(secondi.mean()), "p95": float(np.percentile(secondi, 95)), "massimo": float(secondi.max())},
        "entro_10_s": float((secondi <= 10).mean()),
        "fedelta": valide / proposte if proposte else None, "frasi_proposte": proposte, "frasi_valide": valide,
        "motivi_scarto": dict(motivi), "errori": dict(errori),
    }
    rapporto["motivi_testo_automatico"] = dict(motivi_riserva)
    if scelte.contemporanei == 1:
        # File per la VALUTAZIONE UMANA: aprilo con Excel e, per ogni spiegazione, scrivi nella colonna
        # "corretta" sì oppure no (una frase falsa o fuorviante = no). Serve a misurare la fedeltà "vera".
        tabella = pd.DataFrame({
            "messaggio": [t[:200] for t in testi["testo"]],
            "verdetto": [r["verdetto"] for r in risultati],
            "fonte": [r["fonte"] for r in risultati],
            "spiegazione": [" ".join(r["frasi"]) for r in risultati],
            "consiglio": [r["consiglio"] for r in risultati],
            "corretta": "", "note": "",
        })
        file_csv = Path("ml/models", f"spiegazioni_da_valutare_{datetime.now():%Y-%m-%d}.csv")
        tabella.to_csv(file_csv, index=False, sep=";", encoding="utf-8-sig")
        print(f"File per la valutazione umana: {file_csv}")
    nome = f"valutazione_spiegazioni_{datetime.now():%Y-%m-%d}_x{scelte.contemporanei}.json"
    Path("ml/models", nome).write_text(json.dumps(rapporto, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nRapporto salvato in ml/models/{nome}")


if __name__ == "__main__":
    main()
