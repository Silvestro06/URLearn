"""Test del database: migrazione da una versione precedente e spiegazioni legate alla sessione."""
import sqlite3

import pytest

from backend import database as db

SCHEMA_VECCHIO = """
CREATE TABLE sessioni (id TEXT PRIMARY KEY, creata_il TEXT NOT NULL);
CREATE TABLE analisi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sessione_id TEXT NOT NULL REFERENCES sessioni(id) ON DELETE CASCADE,
    url TEXT, testo TEXT, verdetto TEXT NOT NULL, punteggio INTEGER NOT NULL,
    fattori TEXT NOT NULL DEFAULT '[]', spiegazione TEXT, creata_il TEXT NOT NULL
);
INSERT INTO sessioni VALUES ('s1', '2026-12-01');
INSERT INTO analisi (sessione_id, url, verdetto, punteggio, creata_il)
VALUES ('s1', 'https://vecchio.it', 'Sicuro', 5, '2026-12-01');
"""


@pytest.fixture
def database_temporaneo(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "PERCORSO_DB", tmp_path / "prova.db")
    return tmp_path / "prova.db"


def test_migrazione_di_un_database_vecchio(database_temporaneo):
    conn = sqlite3.connect(database_temporaneo)
    conn.executescript(SCHEMA_VECCHIO)
    conn.close()

    db.inizializza()  # deve aggiungere le colonne nuove senza perdere i dati
    db.inizializza()  # e poterlo rifare senza errori

    with db.connessione() as conn:
        colonne = {r["name"] for r in conn.execute("PRAGMA table_info(analisi)")}
        vecchia = conn.execute("SELECT url, spiegazione_stato FROM analisi").fetchone()
    assert {"spiegazione_stato", "spiegazione_info"} <= colonne
    assert dict(vecchia) == {"url": "https://vecchio.it", "spiegazione_stato": "non_richiesta"}


def test_spiegazione_visibile_solo_alla_propria_sessione(database_temporaneo):
    db.inizializza()
    mia, altra = db.crea_sessione(), db.crea_sessione()
    salvata = db.salva_analisi(mia, "https://x.it", None, "Sospetto", 50)

    assert db.leggi_spiegazione(salvata["id"], mia) == {"stato": "in_preparazione"}
    assert db.leggi_spiegazione(salvata["id"], altra) is None  # un'altra sessione non la vede

    db.aggiorna_spiegazione(salvata["id"], {"fonte": "assistente IA", "frasi": ["Uno.", "Due."],
                                            "consiglio": "Non cliccare.", "frasi_scartate": 1, "fedelta": 0.67})
    assert db.leggi_spiegazione(salvata["id"], mia) == {
        "stato": "pronta", "fonte": "assistente IA", "frasi": ["Uno.", "Due."],
        "consiglio": "Non cliccare.", "frasi_scartate": 1,
    }


# ---------------------------------------------------------------- Tappa 8: cronologia completa

from datetime import datetime, timedelta, timezone  # noqa: E402

UTC = timezone.utc


@pytest.fixture
def database_pronto(database_temporaneo):
    db.inizializza()
    return database_temporaneo


def _cambia_data(id_analisi: int, quando: datetime):
    """Nei test serve fingere che un'analisi sia stata fatta in un giorno preciso."""
    with db.connessione() as conn:
        conn.execute("UPDATE analisi SET creata_il = ? WHERE id = ?", (db.in_formato_db(quando), id_analisi))


def test_formato_delle_date():
    italiana = datetime(2026, 12, 9, 18, 30, tzinfo=timezone(timedelta(hours=1)))
    assert db.in_formato_db(italiana) == "2026-12-09T17:30:00+00:00"        # convertita in UTC
    assert db.in_formato_db(datetime(2026, 12, 9, 17, 30)) == "2026-12-09T17:30:00+00:00"  # senza fuso = UTC


def test_cronologia_con_filtri_e_pagine(database_pronto):
    mia, altra = db.crea_sessione(), db.crea_sessione()
    verdetti = ["Sicuro", "Sospetto", "Pericoloso", "Pericoloso", "Sicuro"]   # dal 1 al 5 dicembre
    ids = []
    for giorno, verdetto in enumerate(verdetti, start=1):
        salvata = db.salva_analisi(mia, f"https://sito{giorno}.it", None, verdetto, 10 * giorno)
        _cambia_data(salvata["id"], datetime(2026, 12, giorno, 10, tzinfo=UTC))
        ids.append(salvata["id"])
    db.salva_analisi(altra, "https://di-un-altro.it", None, "Pericoloso", 90)

    voci, totale = db.cerca_analisi(mia)
    assert totale == 5
    assert [voce["id"] for voce in voci] == ids[::-1]        # dalla più recente

    _, pericolose = db.cerca_analisi(mia, verdetto="Pericoloso")
    assert pericolose == 2                                     # quella dell'altra sessione non conta

    # "dal" è compreso, "al" è escluso: dal 2 dicembre all'inizio del 4 = 2 e 3 dicembre
    voci, totale = db.cerca_analisi(mia, dal=datetime(2026, 12, 2, tzinfo=UTC), al=datetime(2026, 12, 4, tzinfo=UTC))
    assert totale == 2 and {voce["url"] for voce in voci} == {"https://sito2.it", "https://sito3.it"}

    prima_pagina, totale = db.cerca_analisi(mia, quante=2, salta=0)
    ultima_pagina, _ = db.cerca_analisi(mia, quante=2, salta=4)
    assert totale == 5 and len(prima_pagina) == 2 and len(ultima_pagina) == 1
    assert ultima_pagina[0]["id"] == ids[0]                    # la più vecchia è in fondo


def test_dettaglio_ed_eliminazione_solo_della_propria_sessione(database_pronto):
    mia, altra = db.crea_sessione(), db.crea_sessione()
    salvata = db.salva_analisi(mia, "https://x.it", "Un testo di prova", "Sospetto", 50)

    assert db.leggi_analisi(salvata["id"], mia)["testo"] == "Un testo di prova"
    assert db.leggi_analisi(salvata["id"], altra) is None

    assert db.elimina_analisi(salvata["id"], altra) is False   # un'altra sessione non può eliminarla
    assert db.leggi_analisi(salvata["id"], mia) is not None
    assert db.elimina_analisi(salvata["id"], mia) is True
    assert db.leggi_analisi(salvata["id"], mia) is None
    assert db.elimina_analisi(salvata["id"], mia) is False     # già eliminata


def test_svuota_cronologia_solo_della_propria_sessione(database_pronto):
    mia, altra = db.crea_sessione(), db.crea_sessione()
    for numero in range(3):
        db.salva_analisi(mia, f"https://sito{numero}.it", None, "Sicuro", 5)
    db.salva_analisi(altra, "https://altro.it", None, "Sicuro", 5)

    assert db.svuota_cronologia(mia) == 3
    assert db.cerca_analisi(mia)[1] == 0
    assert db.cerca_analisi(altra)[1] == 1


def test_cancellazione_automatica_dopo_90_giorni(database_pronto):
    oggi = datetime(2026, 12, 9, 12, tzinfo=UTC)
    attiva = db.crea_sessione()
    vecchia = db.salva_analisi(attiva, "https://vecchia.it", None, "Sicuro", 5)
    quasi = db.salva_analisi(attiva, "https://quasi.it", None, "Sicuro", 5)
    recente = db.salva_analisi(attiva, "https://recente.it", None, "Sicuro", 5)
    _cambia_data(vecchia["id"], oggi - timedelta(days=91))
    _cambia_data(quasi["id"], oggi - timedelta(days=89))
    _cambia_data(recente["id"], oggi)

    abbandonata = db.crea_sessione()    # sessione vecchia e senza analisi: va cancellata
    with db.connessione() as conn:
        conn.execute("UPDATE sessioni SET creata_il = ?", (db.in_formato_db(oggi - timedelta(days=120)),))

    assert db.elimina_scadute(90, ora=oggi) == {"analisi": 1, "sessioni": 1}
    rimaste = {voce["url"] for voce in db.cerca_analisi(attiva)[0]}
    assert rimaste == {"https://quasi.it", "https://recente.it"}
    assert db.sessione_esiste(attiva)            # vecchia, ma con analisi recenti: resta
    assert not db.sessione_esiste(abbandonata)
    assert db.elimina_scadute(90, ora=oggi) == {"analisi": 0, "sessioni": 0}   # la seconda volta: niente


def test_controllo_preventivo_stesso_contenuto(database_pronto):   # RF-14
    mia, altra = db.crea_sessione(), db.crea_sessione()
    solo_link = db.salva_analisi(mia, "https://x.it", None, "Sicuro", 5)
    link_e_testo = db.salva_analisi(mia, "https://x.it", "Ciao, testo di prova", "Sospetto", 45)

    assert db.cerca_analisi_uguale(mia, "https://x.it", None)["id"] == solo_link["id"]   # NULL = NULL con IS
    assert db.cerca_analisi_uguale(mia, "https://x.it", "Ciao, testo di prova")["id"] == link_e_testo["id"]
    assert db.cerca_analisi_uguale(mia, "https://x.it", "Un altro testo") is None
    assert db.cerca_analisi_uguale(mia, None, "Ciao, testo di prova") is None
    assert db.cerca_analisi_uguale(altra, "https://x.it", None) is None                # solo la propria sessione

    piu_recente = db.salva_analisi(mia, "https://x.it", None, "Sicuro", 7)
    assert db.cerca_analisi_uguale(mia, "https://x.it", None)["id"] == piu_recente["id"]


def test_spiegazioni_interrotte_dallo_spegnimento(database_pronto):
    mia = db.crea_sessione()
    in_corso = db.salva_analisi(mia, "https://a.it", None, "Sicuro", 5)               # "in_preparazione"
    pronta = db.salva_analisi(mia, "https://b.it", None, "Sicuro", 5)
    db.aggiorna_spiegazione(pronta["id"], {"fonte": "assistente IA", "frasi": ["Ok."], "consiglio": "C."})

    assert db.segna_spiegazioni_interrotte() == 1
    assert db.leggi_spiegazione(in_corso["id"], mia)["stato"] == "interrotta"
    assert db.leggi_spiegazione(pronta["id"], mia)["stato"] == "pronta"


def test_un_errore_non_salva_dati_a_meta(database_pronto):   # RNF-19
    mia = db.crea_sessione()
    db.salva_analisi(mia, "https://buona.it", None, "Sicuro", 5)
    with pytest.raises(sqlite3.IntegrityError):
        db.salva_analisi(mia, "https://sbagliata.it", None, "Forse", 5)   # verdetto non ammesso
    with pytest.raises(RuntimeError):
        with db.connessione() as conn:   # transazione interrotta da un errore a metà
            conn.execute("DELETE FROM analisi")
            raise RuntimeError("guasto simulato")
    assert db.cerca_analisi(mia)[1] == 1   # l'analisi buona c'è ancora, la cancellazione è stata annullata
