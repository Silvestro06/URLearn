"""Mostra nel terminale la spiegazione completa di un'analisi (utile per controlli e per la relazione).

Esempi (con .venv attivo):
    python -m ml.mostra_spiegazione --url "http://poste-italiane-verifica.xyz/login.php"
    python -m ml.mostra_spiegazione --testo "Gentile cliente, il suo conto è sospeso. Verifica qui: http://x.top/a"

Nel risultato le parti evidenziate sono tra ⟦ ⟧ con un numero: la legenda sotto spiega ogni numero.
"""
import argparse

from backend.ml import analisi_combinata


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
    scelte = argomenti.parse_args()
    if not scelte.url and not scelte.testo:
        raise SystemExit("Indica almeno --url oppure --testo")

    esito = analisi_combinata.analizza(scelte.url, scelte.testo)
    spiegazione = esito["spiegazione"]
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


if __name__ == "__main__":
    main()
