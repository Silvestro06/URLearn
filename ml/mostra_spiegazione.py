"""Mostra nel terminale la spiegazione completa di un'analisi (utile per controlli e per la relazione).

Esempi (con .venv attivo):
    python -m ml.mostra_spiegazione --url "http://poste-italiane-verifica.xyz/login.php"
    python -m ml.mostra_spiegazione --testo "Gentile cliente, il suo conto è sospeso. Verifica qui: http://x.top/a"
    python -m ml.mostra_spiegazione --testo "..." --llm     (aggiunge la spiegazione dell'assistente IA)

Nel risultato le parti evidenziate sono tra ⟦ ⟧ con un numero: la legenda sotto spiega ogni numero.
"""
import argparse

from backend.ml import analisi_combinata
from backend.ml.mascheramento import descrivi_dati_nascosti
from backend.ml.spiegazione_llm import genera_spiegazione, riscalda_llm


def disegna(segmenti: list[dict]) -> tuple[str, list[str]]:
    legenda, numeri, pezzi = [], {}, []
    for segmento in segmenti:
        if not segmento["motivi"]:
            pezzi.append(segmento["testo"])
            continue
        etichette = []
        for descrizione in segmento["descrizioni"]:
            if descrizione not in numeri:
                numeri[descrizione] = len(numeri) + 1
                legenda.append(f"   [{numeri[descrizione]}] {descrizione}")
            etichette.append(str(numeri[descrizione]))
        pezzi.append(f"⟦{segmento['testo']}⟧{','.join(etichette)}")
    return "".join(pezzi), legenda


def main():
    argomenti = argparse.ArgumentParser(description="Spiegazione di un'analisi URLearn")
    argomenti.add_argument("--url")
    argomenti.add_argument("--testo")
    argomenti.add_argument("--llm", action="store_true", help="mostra anche la spiegazione dell'assistente IA")
    scelte = argomenti.parse_args()
    if not scelte.url and not scelte.testo:
        raise SystemExit("Indica almeno --url oppure --testo")

    esito, _, _, nascosti = analisi_combinata.analizza_con_privacy(scelte.url, scelte.testo)
    spiegazione = esito["spiegazione"]
    if nascosti:
        print(f"\n(Dati personali nascosti prima dell'analisi: {descrivi_dati_nascosti(nascosti)})")
    print(f"\nVERDETTO: {esito['verdetto']}  ({esito['punteggio']}/100)")
    if spiegazione["bonus_concordanza"]:
        print("  (+10 punti: sia un link sia il testo sono sospetti)")

    for scheda in spiegazione["url"]:
        print(f"\n--- LINK ({scheda['origine']}): {scheda['punteggio']}/100 = "
              f"modello {scheda['punteggio_modello']} + regole {scheda['punti_regole']} (massimo 100) ---")
        disegno, legenda = disegna(scheda["segmenti"])
        print("  " + disegno)
        print("\n".join(legenda))
        if scheda["fattori_modello"]:
            print("  Cosa ha guardato il modello nel nome del sito:")
            for f in scheda["fattori_modello"]:
                print(f"   - {f['descrizione']}: {f['valore']}  -> {f['effetto']} ({f['forza']})")

    testo = spiegazione["testo"]
    if testo:
        print(f"\n--- TESTO: {testo['punteggio']}/100 = modello {testo['punteggio_modello']} "
              f"+ regole {testo['punti_regole']} (massimo 100) ---")
        disegno, legenda = disegna(testo["segmenti"])
        print("  " + disegno.replace("\n", "\n  "))
        print("\n".join(legenda))

    if scelte.llm:
        mostra_assistente(esito)


def mostra_assistente(esito: dict):
    print("\n" + "=" * 70 + "\nSPIEGAZIONE DELL'ASSISTENTE\n" + "=" * 70)
    riscalda_llm()  # la prima volta Qwen va caricato nella scheda video: non vogliamo misurare quell'attesa
    r = genera_spiegazione(esito)
    print("Fatti dati all'LLM:")
    for fatto in r["fatti"]:
        print(f"   {fatto['id']}: {fatto['testo']}")
    for numero, tentativo in enumerate(r["tentativi"], start=1):
        if "errore" in tentativo:
            print(f"\nTentativo {numero}: ERRORE -> {tentativo['errore']}")
            continue
        print(f"\nTentativo {numero}: {tentativo['proposte']} frasi proposte, {tentativo['valide']} valide")
        for scartata in tentativo["scartate"]:
            print(f"   SCARTATA: {scartata['testo']!r}\n             motivo: {scartata['motivo']}")
    for tentativo in r["tentativi"]:
        if "risposta" in tentativo:
            print(f"   Risposta non leggibile: {tentativo['risposta']!r}")
    print(f"\nFonte: {r['fonte']}  |  tempo: {r['secondi']} s  |  fedeltà: {r['fedelta']}")
    if r["motivo_riserva"]:
        print(f"Motivo del testo automatico: {r['motivo_riserva']}")
    print("\n" + " ".join(r["frasi"]))
    print(f"Consiglio: {r['consiglio']}")


if __name__ == "__main__":
    main()
