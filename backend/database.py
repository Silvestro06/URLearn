"""Tutto ciò che riguarda il database SQLite: creazione delle tabelle, salvataggio, lettura e cancellazione."""
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Dove si trova il file del database. Si può cambiare con una variabile d'ambiente (RNF-15).
PERCORSO_DB = Path(os.getenv("URLEARN_DB", Path(__file__).parent.parent / "data" / "urlearn.db"))

# Per quanti giorni conserviamo le analisi prima di cancellarle da sole (RNF-16: massimo 90).
GIORNI_CONSERVAZIONE = int(os.getenv("URLEARN_GIORNI_CONSERVAZIONE", "90"))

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


def in_formato_db(data: datetime) -> str:
    """Una data e ora nel formato usato nel database: fuso UTC, precisione al secondo.

    Esempio: 2026-12-09T17:27:12+00:00. Tutte le date salvate hanno questo formato, per questo
    si possono confrontare come semplici testi ("2026-12-01..." viene prima di "2026-12-09...").
    Una data senza fuso orario viene considerata già in UTC.
    """
    if data.tzinfo is None:
        data = data.replace(tzinfo=timezone.utc)
    return data.astimezone(timezone.utc).isoformat(timespec="seconds")


def adesso() -> str:
    """Data e ora attuali in formato standard (fuso orario UTC)."""
    return in_formato_db(datetime.now(timezone.utc))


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


# ---------- Analisi: salvataggio e spiegazione ----------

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
    """Salva la spiegazione dell'assistente (chiamata in sottofondo, dopo la risposta all'utente).

    Se nel frattempo l'utente ha eliminato l'analisi, non succede niente: la riga non c'è più.
    """
    da_mostrare = {chiave: risultato[chiave] for chiave in ("fonte", "frasi", "consiglio")}
    informazioni = {chiave: risultato.get(chiave)
                    for chiave in ("frasi_scartate", "fedelta", "motivo_riserva", "tentativi", "secondi")}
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


def segna_spiegazioni_interrotte() -> int:
    """Da chiamare all'AVVIO del server.

    Le spiegazioni si preparano in sottofondo, dentro il server. Se il server si è fermato proprio
    mentre ne preparava una, quella spiegazione non arriverà mai: invece di lasciarla "in preparazione"
    per sempre (la pagina aspetterebbe all'infinito), la segniamo come "interrotta".
    """
    with connessione() as conn:
        cursore = conn.execute(
            "UPDATE analisi SET spiegazione_stato = 'interrotta' WHERE spiegazione_stato = 'in_preparazione'"
        )
    return cursore.rowcount


# ---------- Cronologia: ricerca, dettaglio, controllo preventivo ----------

def _filtri(id_sessione: str, verdetto: str | None, dal: datetime | None, al: datetime | None):
    """Costruisce la parte WHERE della ricerca.

    SICUREZZA (SQL injection): i pezzi di SQL sono SCRITTI DA NOI e sempre gli stessi; i valori
    scelti dall'utente non finiscono mai dentro il testo della query, ma passano dai segnaposto "?".
    """
    condizioni, valori = ["sessione_id = ?"], [id_sessione]
    if verdetto:
        condizioni.append("verdetto = ?")
        valori.append(verdetto)
    if dal:
        condizioni.append("creata_il >= ?")   # dal: compreso
        valori.append(in_formato_db(dal))
    if al:
        condizioni.append("creata_il < ?")    # al: escluso (il browser manda l'inizio del giorno DOPO)
        valori.append(in_formato_db(al))
    return " AND ".join(condizioni), valori


def cerca_analisi(id_sessione: str, verdetto: str | None = None, dal: datetime | None = None,
                  al: datetime | None = None, quante: int = 10, salta: int = 0) -> tuple[list[dict], int]:
    """Una pagina della cronologia di questa sessione, dalla più recente (RF-12).

    Restituisce (le analisi della pagina, quante analisi in tutto rispettano i filtri).
    "salta" serve per le pagine: per la pagina 3 da 10 voci si saltano le prime 20.
    """
    dove, valori = _filtri(id_sessione, verdetto, dal, al)
    with connessione() as conn:
        totale = conn.execute(f"SELECT COUNT(*) FROM analisi WHERE {dove}", valori).fetchone()[0]
        righe = conn.execute(
            f"""SELECT id, url, testo, verdetto, punteggio, creata_il
                FROM analisi
                WHERE {dove}
                ORDER BY creata_il DESC, id DESC
                LIMIT ? OFFSET ?""",
            [*valori, quante, salta],
        ).fetchall()
    return [dict(riga) for riga in righe], totale


def leggi_analisi(id_analisi: int, id_sessione: str) -> dict | None:
    """Tutta l'analisi salvata, SOLO se appartiene a questa sessione (altrimenti None) (RF-13, RF-18)."""
    with connessione() as conn:
        riga = conn.execute(
            "SELECT * FROM analisi WHERE id = ? AND sessione_id = ?", (id_analisi, id_sessione)
        ).fetchone()
    return dict(riga) if riga else None


def cerca_analisi_uguale(id_sessione: str, url: str | None, testo: str | None) -> dict | None:
    """L'analisi più recente di questa sessione con lo STESSO indirizzo e lo STESSO testo (RF-14).

    "IS" invece di "=": così due valori vuoti (NULL) risultano uguali. Con "=" in SQL NULL = NULL
    non è mai vero, e un'analisi fatta solo sul link non verrebbe mai ritrovata.
    """
    with connessione() as conn:
        riga = conn.execute(
            """SELECT * FROM analisi
               WHERE sessione_id = ? AND url IS ? AND testo IS ?
               ORDER BY creata_il DESC, id DESC
               LIMIT 1""",
            (id_sessione, url, testo),
        ).fetchone()
    return dict(riga) if riga else None


# ---------- Cancellazione (RF-15, RNF-16) ----------

def elimina_analisi(id_analisi: int, id_sessione: str) -> bool:
    """Elimina UNA analisi, solo se appartiene a questa sessione. True se è stata eliminata."""
    with connessione() as conn:
        cursore = conn.execute(
            "DELETE FROM analisi WHERE id = ? AND sessione_id = ?", (id_analisi, id_sessione)
        )
    return cursore.rowcount > 0


def svuota_cronologia(id_sessione: str) -> int:
    """Elimina TUTTE le analisi di questa sessione. Restituisce quante ne ha eliminate."""
    with connessione() as conn:
        cursore = conn.execute("DELETE FROM analisi WHERE sessione_id = ?", (id_sessione,))
    return cursore.rowcount


def elimina_scadute(giorni: int = GIORNI_CONSERVAZIONE, ora: datetime | None = None) -> dict:
    """Cancella i dati più vecchi di "giorni" giorni (RNF-16: conservazione limitata).

    - le analisi salvate più di 90 giorni fa;
    - le sessioni create più di 90 giorni fa che non hanno più analisi (le sessioni ancora
      usate, con analisi recenti, restano).
    "ora" serve solo ai test, per simulare una data diversa da oggi.
    Tutto avviene in UNA transazione: o si cancella tutto, o niente (RNF-19).
    """
    limite = in_formato_db((ora or datetime.now(timezone.utc)) - timedelta(days=giorni))
    with connessione() as conn:
        analisi = conn.execute("DELETE FROM analisi WHERE creata_il < ?", (limite,)).rowcount
        sessioni = conn.execute(
            """DELETE FROM sessioni
               WHERE creata_il < ?
               AND NOT EXISTS (SELECT 1 FROM analisi WHERE analisi.sessione_id = sessioni.id)""",
            (limite,),
        ).rowcount
    return {"analisi": analisi, "sessioni": sessioni}
