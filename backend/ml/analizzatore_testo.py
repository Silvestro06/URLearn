"""Analisi del testo di un'email o di un SMS: modello multilingue + regole sul testo."""
import os
import re
from functools import lru_cache
from pathlib import Path

import joblib

from backend.ml.analizzatore_url import ModelloNonDisponibile
from backend.ml.evidenziazioni import segmenta
from backend.ml.preparazione_testo import pulisci_testo
from backend.ml.punteggio import probabilita_a_punteggio, punteggio_con_regole, verdetto_da_punteggio
from backend.ml.regole_testo import estrai_link, segnali_testo

PERCORSO_MODELLO_TESTO = Path(os.getenv(
    "URLEARN_MODELLO_TESTO",
    Path(__file__).parent.parent.parent / "ml" / "models" / "modello_testo.joblib",
))


FRASI_MASSIME = 20        # il modello legge solo l'inizio del testo: oltre, le frasi non contano
PUNTI_FRASE_SOSPETTA = 5  # una frase "pesa" se toglierla abbassa il punteggio di almeno 5 punti
_SEPARATORE_FRASI = re.compile(r"(?<=[.!?])\s+|\n+")


# Abbreviazioni dopo le quali il punto NON chiude la frase ("ordine n. 102", "Sig. Rossi")
ABBREVIAZIONI = {
    "n.", "nr.", "num.", "es.", "ecc.", "sig.", "sig.ra", "sigg.", "dott.", "dott.ssa", "prof.", "prof.ssa",
    "ing.", "avv.", "geom.", "tel.", "cell.", "fax.", "pag.", "art.", "cap.", "rif.", "prot.", "c.a.",
    "s.p.a.", "s.r.l.", "mr.", "mrs.", "ms.", "dr.", "no.", "e.g.", "i.e.", "vs.", "etc.",
}


def _finisce_con_abbreviazione(pezzo: str) -> bool:
    ultima = pezzo.split()[-1].lower() if pezzo.split() else ""
    return ultima in ABBREVIAZIONI or bool(re.fullmatch(r"[a-zà-ÿ]\.", ultima))  # anche iniziali: "M. Rossi"


def dividi_in_frasi(testo: str) -> list[tuple[int, int]]:
    """Posizioni (inizio, fine) delle frasi. Si divide solo dopo . ! ? seguiti da uno spazio, o a capo:
    così i punti dentro i link (sito.it/pagina) e nei numeri (1.250,00) non spezzano la frase.
    Non si divide nemmeno dopo le abbreviazioni ("n.", "Sig.", "Dott."...)."""
    frasi, inizio = [], 0
    for separatore in _SEPARATORE_FRASI.finditer(testo):
        if "\n" not in separatore.group() and _finisce_con_abbreviazione(testo[inizio:separatore.start()]):
            continue
        frasi.append((inizio, separatore.start()))
        inizio = separatore.end()
    frasi.append((inizio, len(testo)))
    return [(a, b) for a, b in frasi if testo[a:b].strip()]


def contributi_frasi(testo: str, calcola_punteggi, punteggio_completo: float) -> list[dict]:
    """OCCLUSIONE: togliamo una frase alla volta e guardiamo di quanto scende il punteggio del modello.

    È una spiegazione FEDELE (RF-09): non indoviniamo cosa "pensa" il modello, lo misuriamo
    facendogli rileggere il messaggio senza quella frase.
    calcola_punteggi: funzione che riceve un elenco di testi e restituisce i loro punteggi 0-100.
    """
    frasi = dividi_in_frasi(testo)[:FRASI_MASSIME]
    if len(frasi) < 2:
        return []  # con una sola frase non c'è nulla da confrontare
    senza = [testo[:a] + testo[b:] for a, b in frasi]
    punteggi_senza = calcola_punteggi(senza)
    risultato = []
    for (a, b), punteggio_senza in zip(frasi, punteggi_senza):
        punti = round(punteggio_completo - punteggio_senza)
        if punti >= PUNTI_FRASE_SOSPETTA:
            risultato.append({"inizio": a, "fine": b, "testo": testo[a:b], "punti": punti})
    return sorted(risultato, key=lambda f: f["punti"], reverse=True)


@lru_cache(maxsize=1)
def carica_modello_testo() -> dict:
    """Carica UNA sola volta il classificatore e il modello multilingue."""
    if not PERCORSO_MODELLO_TESTO.exists():
        raise ModelloNonDisponibile(
            f"Modello non trovato in {PERCORSO_MODELLO_TESTO}. Esegui: python -m ml.addestra_modello_testo"
        )
    from sentence_transformers import SentenceTransformer  # libreria pesante: la carichiamo solo qui

    pacchetto = joblib.load(PERCORSO_MODELLO_TESTO)
    pacchetto["codificatore"] = SentenceTransformer(pacchetto["nome_modello_embedding"])
    return pacchetto


def _punteggi_modello(pacchetto: dict, testi: list[str]) -> list[float]:
    vettori = pacchetto["codificatore"].encode(
        [pulisci_testo(t) for t in testi], normalize_embeddings=True, convert_to_numpy=True
    )
    probabilita = pacchetto["classificatore"].predict_proba(vettori)[:, 1]
    return [probabilita_a_punteggio(float(p), pacchetto["soglia_sospetto"], pacchetto["soglia_pericoloso"])
            for p in probabilita]


def analizza_testo(testo: str) -> dict:
    pacchetto = carica_modello_testo()
    punteggio_modello = _punteggi_modello(pacchetto, [testo])[0]
    segnali = segnali_testo(testo)
    punteggio = punteggio_con_regole(punteggio_modello, segnali)

    frasi = contributi_frasi(testo, lambda testi: _punteggi_modello(pacchetto, testi), punteggio_modello)
    evidenziazioni = [
        {"inizio": a, "fine": b, "id": s["id"], "descrizione": s["descrizione"]}
        for s in segnali for a, b in s["posizioni"]
    ] + [
        {"inizio": f["inizio"], "fine": f["fine"], "id": "frase_sospetta",
         "descrizione": f"Secondo il modello di IA questa frase aumenta il rischio di {f['punti']} punti"}
        for f in frasi
    ]
    return {
        "punteggio": punteggio,
        "verdetto": verdetto_da_punteggio(punteggio),
        "punteggio_modello": round(punteggio_modello),
        "punti_regole": sum(s["punti"] for s in segnali),
        "segnali": segnali,
        "link": estrai_link(testo),
        "frasi": [{"testo": f["testo"], "punti": f["punti"]} for f in frasi],
        "evidenziazioni": evidenziazioni,
        "segmenti": segmenta(testo, evidenziazioni),
    }
