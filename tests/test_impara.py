"""Test dei contenuti della sezione Impara (Tappa 9, RF-16 e RF-17).

Controllano che il file delle unità sia scritto bene e, soprattutto, che OGNI segnale che
URLearn può mostrare porti a un'unità formativa (RF-17): se domani aggiungiamo una regola
e ci dimentichiamo di collegarla, questo test fallisce e ce lo ricorda.
"""
import json
import re
from pathlib import Path

from backend.ml import regole_url
from backend.ml.caratteristiche_url import CARATTERISTICHE_DOMINIO
from backend.ml.regole_testo import CATEGORIE

FILE_IMPARA = Path(__file__).parent.parent / "frontend" / "data" / "impara.json"
DATI = json.loads(FILE_IMPARA.read_text(encoding="utf-8"))

# Segnali che non vengono da una regola ma dal modello o dall'analisi combinata
ALTRI_SEGNALI = {"frase_sospetta", "link_sospetto", "contenuto_sospetto", "nome_sito_sospetto", "concordanza"}


def segnali_possibili() -> set[str]:
    regole_indirizzo = set(re.findall(r'\(\s*"([a-z_]+)",', Path(regole_url.__file__).read_text(encoding="utf-8")))
    return set(CATEGORIE) | regole_indirizzo | {"parole_sospette_percorso"} | set(CARATTERISTICHE_DOMINIO) \
        | ALTRI_SEGNALI


def test_unita_scritte_bene():
    categorie = {c["id"] for c in DATI["categorie"]}
    ids = [u["id"] for u in DATI["unita"]]
    assert len(ids) == len(set(ids))                                   # nessun doppione
    for unita in DATI["unita"]:
        assert re.fullmatch(r"[a-z_]+", unita["id"]), unita["id"]      # usabile come ancora: impara.html#id
        assert unita["categoria"] in categorie
        assert unita["titolo"] and unita["in_breve"] and unita["paragrafi"] and unita["come_difendersi"]
        for termine in unita["termini"]:
            assert termine["nome"] and termine["spiegazione"]          # RNF-10: ogni termine tecnico è spiegato
    assert all(any(u["categoria"] == c for u in DATI["unita"]) for c in categorie)   # nessuna categoria vuota
    assert sum(u["categoria"] == "casi" for u in DATI["unita"]) >= 3   # RF-16: anche casi studio


def test_ogni_segnale_porta_a_una_sola_unita():
    possibili = segnali_possibili()
    assert {"chiocciola", "accorciatore", "urgenza", "num_trattini_nome"} <= possibili   # la ricerca funziona
    collegati = [s for u in DATI["unita"] for s in u["segnali"]]
    assert len(collegati) == len(set(collegati)), "un segnale è collegato a più unità"
    assert set(collegati) <= possibili, f"segnali inesistenti: {set(collegati) - possibili}"
    assert possibili <= set(collegati), f"segnali senza unità formativa: {possibili - set(collegati)}"
