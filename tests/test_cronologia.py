"""Test della ricostruzione di un'analisi salvata (Tappa 8, RF-13).

Il risultato riaperto dalla cronologia deve avere la STESSA forma di una nuova analisi
(lo controlla lo schema RisultatoAnalisi), anche per le analisi salvate da versioni vecchie.
"""
import json

from backend.cronologia import fattori_da_salvare, risultato_salvato
from backend.schemas import RisultatoAnalisi

ESITO = {
    "punteggio": 82,
    "verdetto": "Pericoloso",
    "punteggio_url": 82,
    "punteggio_testo": 61,
    "segnali": [
        {"id": "marchio_imitato", "punti": 35, "descrizione": "Compare il nome di un marchio noto...",
         "origine": "indirizzo inserito", "parole": [], "posizioni": [[8, 13]]},
    ],
    "spiegazione": {
        "url": [{
            "origine": "indirizzo inserito", "indirizzo": "https://poste-verifica.com", "punteggio": 82,
            "punteggio_modello": 60, "punti_regole": 35,
            "fattori_modello": [{"caratteristica": "num_trattini_nome", "descrizione": "Numero di trattini",
                                 "valore": "1", "effetto": "aumenta il rischio", "forza": "forte",
                                 "contributo": 1.2}],
            "segmenti": [{"testo": "https://", "motivi": [], "descrizioni": []},
                         {"testo": "poste", "motivi": ["marchio_imitato"], "descrizioni": ["Marchio imitato"]}],
        }],
        "testo": {"punteggio": 61, "punteggio_modello": 51, "punti_regole": 10,
                  "frasi": [{"testo": "Accedi subito.", "punti": 12}],
                  "segmenti": [{"testo": "Accedi subito.", "motivi": ["frase_sospetta"], "descrizioni": ["Frase"]}]},
        "bonus_concordanza": False,
    },
}


def riga(fattori, **altro):
    """Una riga come quelle del database (la colonna "fattori" contiene un testo JSON)."""
    base = {"id": 7, "creata_il": "2026-12-09T17:27:12+00:00", "verdetto": "Pericoloso", "punteggio": 82,
            "url": "https://poste-verifica.com", "testo": "Accedi subito. [email nascosta]",
            "fattori": fattori if isinstance(fattori, str) else json.dumps(fattori),
            "spiegazione_stato": "pronta"}
    base.update(altro)
    return base


def test_analisi_nuova_ricostruita_completa():
    salvata = riga(fattori_da_salvare(ESITO, {"email": 1}))
    risultato = RisultatoAnalisi.model_validate(risultato_salvato(salvata, da_cronologia=True))

    assert risultato.verdetto == "Pericoloso" and risultato.punteggio == 82
    assert (risultato.punteggio_url, risultato.punteggio_testo) == (82, 61)
    assert risultato.segnali[0].id == "marchio_imitato"
    assert risultato.spiegazione.url[0].segmenti[1].motivi == ["marchio_imitato"]
    assert risultato.spiegazione.testo.frasi[0].punti == 12
    assert risultato.dati_nascosti == {"email": 1}
    assert risultato.descrizione_dati_nascosti == "1 indirizzo email"
    assert risultato.da_cronologia is True
    assert risultato.spiegazione_llm_stato == "pronta"


def test_analisi_della_tappa_6_senza_punteggi_parziali():
    vecchia = riga({"segnali": ESITO["segnali"], "spiegazione": ESITO["spiegazione"]})
    risultato = RisultatoAnalisi.model_validate(risultato_salvato(vecchia))
    assert risultato.punteggio_url is None and risultato.dati_nascosti == {}
    assert risultato.spiegazione is not None and risultato.da_cronologia is False


def test_analisi_delle_prime_versioni():
    primissima = riga("[]", spiegazione_stato="non_richiesta")      # Tappa 3: nessun fattore
    risultato = RisultatoAnalisi.model_validate(risultato_salvato(primissima))
    assert risultato.segnali == [] and risultato.spiegazione is None
    assert risultato.spiegazione_llm_stato == "non_richiesta"

    elenco = riga([{"id": "senza_https", "punti": 10, "descrizione": "Il sito non usa HTTPS"},
                   {"id": "segnale_rotto"}])                             # Tappe 4-5: solo l'elenco dei segnali
    risultato = RisultatoAnalisi.model_validate(risultato_salvato(elenco))
    assert [segnale.id for segnale in risultato.segnali] == ["senza_https"]   # quello incompleto è scartato


def test_dati_rovinati_non_bloccano_la_pagina():
    for fattori in ("{non è json", "null", "42", json.dumps({"spiegazione": {"url": "sbagliato"}})):
        risultato = RisultatoAnalisi.model_validate(risultato_salvato(riga(fattori)))
        assert risultato.segnali == [] and risultato.spiegazione is None
