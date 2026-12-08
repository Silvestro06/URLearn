"""Dalle "parti da evidenziare" ai SEGMENTI da mostrare sulla pagina (RF-08).

Un'evidenziazione è: {"inizio": 8, "fine": 13, "id": "marchio_imitato", "descrizione": "..."}
(come nelle stringhe Python: il carattere "fine" è escluso).

Le evidenziazioni possono sovrapporsi (es. una parola sospetta dentro una frase sospetta).
segmenta() divide il testo in pezzi consecutivi: ogni pezzo sa quali motivi lo riguardano.
Così la pagina deve solo "dipingere" i pezzi, senza calcoli complicati.
"""


def segmenta(testo: str, evidenziazioni: list[dict]) -> list[dict]:
    valide = [
        e for e in evidenziazioni
        if 0 <= e["inizio"] < e["fine"] <= len(testo)
    ]
    confini = sorted({0, len(testo)} | {e["inizio"] for e in valide} | {e["fine"] for e in valide})

    segmenti = []
    for inizio, fine in zip(confini, confini[1:]):
        coprono = [e for e in valide if e["inizio"] <= inizio and fine <= e["fine"]]
        motivi = list(dict.fromkeys(e["id"] for e in coprono))
        descrizioni = list(dict.fromkeys(e["descrizione"] for e in coprono))
        pezzo = testo[inizio:fine]
        # Se il pezzo ha gli stessi motivi E le stesse descrizioni del precedente, li uniamo.
        # (Controllare anche le descrizioni è necessario: due frasi sospette hanno lo stesso motivo
        # ma pesi diversi, e unirle farebbe sparire il peso della seconda.)
        if segmenti and segmenti[-1]["motivi"] == motivi and segmenti[-1]["descrizioni"] == descrizioni:
            segmenti[-1]["testo"] += pezzo
        else:
            segmenti.append({"testo": pezzo, "motivi": motivi, "descrizioni": descrizioni})
    return segmenti
