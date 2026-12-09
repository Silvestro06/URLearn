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
