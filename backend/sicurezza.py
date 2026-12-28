"""Protezioni del server (Tappa 10a).

1. Intestazioni HTTP di sicurezza su ogni risposta: dicono al browser che cosa può fare la pagina.
2. Un limite alla grandezza delle richieste (RNF-14).
3. Un limite al numero di analisi che una persona può chiedere in un minuto (RNF-14).
4. La pulizia dei caratteri di controllo nell'input (RNF-14).

Questo file non usa FastAPI: è Python "puro", così ogni protezione si può provare da sola.
"""
import json
import math
import os
import re
import threading
import time
from collections import deque

# ---------------------------------------------------------------- 1. Intestazioni di sicurezza

# Content Security Policy (CSP): il browser può caricare script, stili e immagini SOLO dal nostro sito.
# Se qualcuno riuscisse a inserire del codice nella pagina (attacco XSS), il browser si rifiuterebbe
# di eseguirlo. Le nostre pagine non hanno script o stili scritti dentro l'HTML: tutto sta nei file
# .js e .css, quindi la politica più severa non toglie nulla.
POLITICA_CONTENUTI = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self'",
    "connect-src 'self'",
    "font-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])

# La documentazione automatica delle API (/docs, RNF-22) usa script esterni: lì la CSP non si applica.
PERCORSI_DOCUMENTAZIONE = ("/docs", "/redoc", "/openapi.json")

INTESTAZIONI_SEMPRE = {
    "X-Content-Type-Options": "nosniff",            # il browser non "indovina" il tipo dei file
    "X-Frame-Options": "DENY",                       # nessun altro sito può mostrarci dentro una cornice
    "Referrer-Policy": "no-referrer",                # aprendo un link non riveliamo da quale pagina si arriva
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",  # niente fotocamera, microfono, posizione
    "Cross-Origin-Opener-Policy": "same-origin",     # le finestre aperte da altri siti non possono controllarci
}


def intestazioni_sicurezza(percorso: str) -> dict[str, str]:
    """Le intestazioni da aggiungere alla risposta per l'indirizzo richiesto."""
    intestazioni = dict(INTESTAZIONI_SEMPRE)
    if not percorso.startswith(PERCORSI_DOCUMENTAZIONE):
        intestazioni["Content-Security-Policy"] = POLITICA_CONTENUTI
    if percorso.startswith("/api/"):
        intestazioni["Cache-Control"] = "no-store"   # la cronologia è personale: niente copie salvate dal browser
    else:
        # Pagine, stili e disegni: il browser può tenerne una copia, ma prima di usarla ci chiede se è cambiata
        # (la risposta "è uguale" è di pochi byte). Così, dopo un aggiornamento, nessuno vede ancora il sito vecchio.
        intestazioni["Cache-Control"] = "no-cache"
    return intestazioni


# ---------------------------------------------------------------- 2. Grandezza massima delle richieste

# Il testo più lungo ammesso è di 5000 caratteri: anche nel caso peggiore la richiesta sta in 64 KB.
# Una richiesta più grande viene respinta SUBITO, prima di leggerla tutta in memoria.
CORPO_MASSIMO = 64 * 1024
MESSAGGIO_TROPPO_GRANDE = "La richiesta è troppo grande. Accorcia il testo e riprova."
MESSAGGIO_SENZA_LUNGHEZZA = "La richiesta deve indicare la propria lunghezza."


def controlla_lunghezza(scope: dict) -> tuple[int, str] | None:
    """None se la richiesta va bene; altrimenti (codice di errore, messaggio).

    Ogni richiesta con un contenuto dichiara in anticipo quanto è lunga (intestazione Content-Length):
    i browser lo fanno sempre. Esiste però anche l'invio "a pezzi" (Transfer-Encoding: chunked), in
    cui la lunghezza si scopre solo alla fine: non ci serve, e lo rifiutiamo, così nessuno può
    aggirare il limite dei 64 KB.
    """
    intestazioni = {nome.lower(): valore for nome, valore in scope.get("headers", [])}
    if b"transfer-encoding" in intestazioni:
        return 411, MESSAGGIO_SENZA_LUNGHEZZA
    try:
        lunghezza = int(intestazioni.get(b"content-length", b"0"))
    except ValueError:
        return 400, "La richiesta non è valida."
    if lunghezza > CORPO_MASSIMO:
        return 413, MESSAGGIO_TROPPO_GRANDE
    return None


class MiddlewareSicurezza:
    """Un "filtro" tra Internet e il server: controlla ogni richiesta e completa ogni risposta.

    È scritto come middleware ASGI di base (la forma più semplice che FastAPI accetta) invece che
    con @app.middleware: così non rallenta le risposte e non interferisce con la spiegazione
    preparata in sottofondo dopo aver già risposto (RNF-01, RNF-02).
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":           # per esempio i messaggi di avvio e spegnimento del server
            await self.app(scope, receive, send)
            return

        aggiunte = [(nome.lower().encode("latin-1"), valore.encode("latin-1"))
                    for nome, valore in intestazioni_sicurezza(scope.get("path", "")).items()]

        problema = controlla_lunghezza(scope)
        if problema:
            codice, messaggio = problema
            corpo = json.dumps({"errore": messaggio}, ensure_ascii=False).encode("utf-8")
            await send({"type": "http.response.start", "status": codice,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"content-length", str(len(corpo)).encode("latin-1")), *aggiunte]})
            await send({"type": "http.response.body", "body": corpo})
            return

        async def invia_con_intestazioni(messaggio):
            if messaggio["type"] == "http.response.start":
                presenti = {nome.lower() for nome, _ in messaggio.get("headers", [])}
                mancanti = [(nome, valore) for nome, valore in aggiunte if nome not in presenti]
                messaggio = {**messaggio, "headers": [*messaggio.get("headers", []), *mancanti]}
            await send(messaggio)

        await self.app(scope, receive, invia_con_intestazioni)


# ---------------------------------------------------------------- 3. Limite alle analisi

class LimiteAnalisi:
    """Quante analisi si possono chiedere in un minuto, per persona e per indirizzo IP.

    Funziona a "finestra scorrevole": si contano le analisi degli ultimi 60 secondi.
    - Il limite per persona usa la sessione anonima (il cookie, RF-18).
    - Il limite per indirizzo IP ferma chi cancella i cookie a ogni richiesta, che si presenterebbe
      sempre come un visitatore nuovo. È più alto, perché più persone possono uscire su Internet con
      lo stesso indirizzo (per esempio tutti i computer di un'aula collegati alla stessa rete).
    Chi non ha ancora una sessione (sessione = None) è contato solo per indirizzo IP.
    Una richiesta respinta NON viene contata: chi aspetta il tempo indicato può riprovare.
    """

    def __init__(self, per_sessione: int, per_indirizzo: int, secondi: float = 60.0, orologio=time.monotonic):
        self.per_sessione = per_sessione
        self.per_indirizzo = per_indirizzo
        self.secondi = secondi
        self._orologio = orologio                 # nei test si usa un orologio finto, per non aspettare davvero
        self._sessioni: dict[str, deque] = {}
        self._indirizzi: dict[str, deque] = {}
        self._lucchetto = threading.Lock()         # il server risponde a più richieste insieme

    def _recenti(self, tabella: dict, chiave: str, adesso: float) -> deque:
        momenti = tabella.setdefault(chiave, deque())
        while momenti and adesso - momenti[0] >= self.secondi:
            momenti.popleft()                      # questa analisi è più vecchia di un minuto: non conta più
        return momenti

    def prova(self, sessione: str | None, indirizzo: str) -> int:
        """0 se l'analisi è consentita (e viene contata); altrimenti quanti secondi bisogna aspettare."""
        adesso = self._orologio()
        with self._lucchetto:
            conteggi = [(self._recenti(self._indirizzi, indirizzo, adesso), self.per_indirizzo)]
            if sessione is not None:
                conteggi.append((self._recenti(self._sessioni, sessione, adesso), self.per_sessione))
            attese = [momenti[0] + self.secondi - adesso for momenti, massimo in conteggi if len(momenti) >= massimo]
            if attese:
                return max(1, math.ceil(max(attese)))
            for momenti, _ in conteggi:
                momenti.append(adesso)
            self._togli_chiavi_ferme(adesso)
            return 0

    def conta_nuova_sessione(self, sessione: str) -> None:
        """Una sessione appena nata eredita l'analisi che l'ha creata: così anche la prima analisi
        di un visitatore nuovo conta nel suo limite personale (10 al minuto vuol dire 10, non 11)."""
        with self._lucchetto:
            self._sessioni.setdefault(sessione, deque()).append(self._orologio())

    def _togli_chiavi_ferme(self, adesso: float) -> None:
        """Ogni tanto dimentichiamo sessioni e indirizzi fermi da più di un minuto: la memoria non cresce."""
        for tabella in (self._sessioni, self._indirizzi):
            if len(tabella) > 5000:
                for chiave in [c for c, m in tabella.items() if not m or adesso - m[-1] >= self.secondi]:
                    del tabella[chiave]


ANALISI_PER_MINUTO = int(os.getenv("URLEARN_ANALISI_PER_MINUTO", "10"))
ANALISI_PER_MINUTO_IP = int(os.getenv("URLEARN_ANALISI_PER_MINUTO_IP", "60"))
limite_analisi = LimiteAnalisi(ANALISI_PER_MINUTO, ANALISI_PER_MINUTO_IP)


def messaggio_attesa(secondi: int) -> str:
    unita = "secondo" if secondi == 1 else "secondi"
    return f"Hai chiesto molte analisi in poco tempo. Aspetta {secondi} {unita} e riprova."


# ---------------------------------------------------------------- 4. Caratteri di controllo

# Caratteri invisibili di "controllo" (codici da 0 a 31 e da 127 a 159). Nel testo teniamo solo
# a capo e tabulazione; negli indirizzi web non ne è ammesso nessuno.
_CONTROLLO_NEL_TESTO = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_CONTROLLO_NELL_INDIRIZZO = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def togli_caratteri_di_controllo(testo: str) -> str:
    """Toglie dal testo i caratteri invisibili che non servono all'analisi e potrebbero confondere
    il database o la pagina (per esempio il carattere "nullo"). A capo e tabulazioni restano."""
    return _CONTROLLO_NEL_TESTO.sub("", testo)


def ha_caratteri_di_controllo(indirizzo: str) -> bool:
    return bool(_CONTROLLO_NELL_INDIRIZZO.search(indirizzo))
