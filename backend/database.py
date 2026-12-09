"""Tutto ciò che riguarda il database SQLite: creazione delle tabelle, salvataggio e lettura."""
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

# Dove si trova il file del database. Si può cambiare con una variabile d'ambiente (RNF-15).
PERCORSO_DB = Path(os.getenv("URLEARN_DB", Path(__file__).parent.parent / "data" / "urlearn.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessioni (
    id        TEXT PRIMARY KEY,
    creata_il TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analisi (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    sessione_id TEXT NOT NULL REFERENCES sessioni(id) ON DELETE CASCADE,
    url         TEXT,
    testo       TEXT,
    verdetto    TEXT NOT NULL CHECK (verdetto IN ('Sicuro', 'Sospetto', 'Pericoloso')),
    punteggio   INTEGER NOT NULL CHECK (punteggio BETWEEN 0 AND 100),
    fattori     TEXT NOT NULL DEFAULT '[]',
    spiegazione TEXT,
    spiegazione_stato TEXT NOT NULL DEFAULT 'non_richiesta',
    spiegazione_info  TEXT,
    creata_il   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_analisi_sessione_data ON analisi (sessione_id, creata_il);
"""


def adesso() -> str:
    """Data e ora attuali in formato standard (fuso orario UTC)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connessione():
    """Apre il database, esegue le operazioni in una TRANSAZIONE e lo richiude sempre."""
    conn = sqlite3.connect(PERCORSO_DB, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:  # se tutto va bene salva (commit), se c'è un errore annulla tutto (rollback)
            yield conn
    finally:
        conn.close()


# Colonne aggiunte DOPO la prima versione del database (Tappa 7). Se il database esiste già,
# CREATE TABLE IF NOT EXISTS non le aggiunge: lo fa la "migrazione" qui sotto.
COLONNE_AGGIUNTE = {
    "spiegazione_stato": "TEXT NOT NULL DEFAULT 'non_richiesta'",
    "spiegazione_info": "TEXT",
}


def _migra(conn):
    """Aggiunge le colonne mancanti a un database creato con una versione precedente.

    Le analisi già salvate restano: ricevono il valore predefinito della nuova colonna.
    """
    esistenti = {riga["name"] for riga in conn.execute("PRAGMA table_info(analisi)")}
    for nome, definizione in COLONNE_AGGIUNTE.items():
        if nome not in esistenti:
            conn.execute(f"ALTER TABLE analisi ADD COLUMN {nome} {definizione}")


def inizializza():
    """Crea la cartella e le tabelle, se non esistono già. Si esegue all'avvio del server."""
    PERCORSO_DB.parent.mkdir(parents=True, exist_ok=True)
    with connessione() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        _migra(conn)


# ---------- Sessioni ----------

def crea_sessione() -> str:
    id_sessione = secrets.token_urlsafe(32)
    with connessione() as conn:
        conn.execute("INSERT INTO sessioni (id, creata_il) VALUES (?, ?)", (id_sessione, adesso()))
    return id_sessione


def sessione_esiste(id_sessione: str) -> bool:
    with connessione() as conn:
        riga = conn.execute("SELECT 1 FROM sessioni WHERE id = ?", (id_sessione,)).fetchone()
    return riga is not None


# ---------- Analisi ----------

def salva_analisi(id_sessione, url, testo, verdetto, punteggio, fattori=None,
                  spiegazione_stato="in_preparazione") -> dict:
    """Salva un'analisi. ATTENZIONE: url e testo devono essere GIÀ MASCHERATI (dati personali nascosti)."""
    creata_il = adesso()
    with connessione() as conn:
        cursore = conn.execute(
            """INSERT INTO analisi
               (sessione_id, url, testo, verdetto, punteggio, fattori, spiegazione_stato, creata_il)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (id_sessione, url, testo, verdetto, punteggio,
             json.dumps(fattori or [], ensure_ascii=False), spiegazione_stato, creata_il),
        )
    return {"id": cursore.lastrowid, "creata_il": creata_il}


def aggiorna_spiegazione(id_analisi: int, risultato: dict):
    """Salva la spiegazione dell'assistente (chiamata in sottofondo, dopo la risposta all'utente)."""
    da_mostrare = {chiave: risultato[chiave] for chiave in ("fonte", "frasi", "consiglio")}
    informazioni = {chiave: risultato.get(chiave) for chiave in ("frasi_scartate", "fedelta", "tentativi", "secondi")}
    with connessione() as conn:
        conn.execute(
            "UPDATE analisi SET spiegazione = ?, spiegazione_info = ?, spiegazione_stato = 'pronta' WHERE id = ?",
            (json.dumps(da_mostrare, ensure_ascii=False), json.dumps(informazioni, ensure_ascii=False), id_analisi),
        )


def leggi_spiegazione(id_analisi: int, id_sessione: str) -> dict | None:
    """La spiegazione di un'analisi, SOLO se appartiene a questa sessione (altrimenti None)."""
    with connessione() as conn:
        riga = conn.execute(
            """SELECT spiegazione, spiegazione_stato, spiegazione_info FROM analisi
               WHERE id = ? AND sessione_id = ?""",
            (id_analisi, id_sessione),
        ).fetchone()
    if riga is None:
        return None
    risultato = {"stato": riga["spiegazione_stato"]}
    if riga["spiegazione"]:
        risultato.update(json.loads(riga["spiegazione"]))
    if riga["spiegazione_info"]:
        risultato["frasi_scartate"] = json.loads(riga["spiegazione_info"]).get("frasi_scartate") or 0
    return risultato


def ultime_analisi(id_sessione: str, quante: int = 20) -> list[dict]:
    with connessione() as conn:
        righe = conn.execute(
            """SELECT id, url, testo, verdetto, punteggio, creata_il
               FROM analisi
               WHERE sessione_id = ?
               ORDER BY creata_il DESC, id DESC
               LIMIT ?""",
            (id_sessione, quante),
        ).fetchall()
    return [dict(riga) for riga in righe]
