"""Prova di carico di URLearn (Tappa 10b): RNF-01, RNF-02 e RNF-03.

CHE COSA FA
Simula più persone che usano URLearn nello stesso momento. Ogni persona simulata ha il suo
"browser" (i suoi cookie, quindi la sua sessione e la sua cronologia) e ripete questo giro:
  1. chiede un'analisi, come chi preme "Analizza";
  2. aspetta la spiegazione in parole semplici, chiedendola al server ogni mezzo secondo,
     come fa la pagina;
  3. apre la cronologia;
  4. legge il risultato per un po' (una pausa a caso, di solito tra 10 e 20 secondi), poi ricomincia.
Tutte le persone partono nello stesso istante: il primo giro è un vero arrivo simultaneo.
Prima c'è una prova "di riferimento" con una persona sola, per poter fare il confronto.
Ogni analisi viene rifatta davvero (forza_nuova), mai ripresa dalla cronologia: è il caso peggiore.
Alla fine ogni persona simulata svuota la sua cronologia: nel database non resta niente.

COME SI USA
Con il server acceso in un'altra finestra di PowerShell (python -m uvicorn backend.main:app):
    python strumenti/prova_di_carico.py
Opzioni principali:
    --utenti 10        quante persone simulate (predefinito: 10)
    --durata 180       quanti secondi dura la prova con tutte le persone (predefinito: 180)
    --indirizzo URL    dove risponde il server (predefinito: http://127.0.0.1:8000)
    --certificato FILE il certificato dell'autorità di Caddy, se Windows non lo conosce già
Con Docker (Tappa 10c) il sito è in HTTPS:
    python strumenti/prova_di_carico.py --indirizzo https://localhost

I RISULTATI
Sullo schermo, con il confronto con i requisiti, e in un file JSON nella cartella
docs/prove_di_carico/: conservalo, è la prova che i requisiti sono rispettati.

Usa solo la libreria standard di Python: non serve installare niente.
"""
import argparse
import http.cookiejar
import json
import math
import random
import socket
import ssl
import statistics
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

# I limiti scritti nei requisiti
VERDETTO_P95_MASSIMO = 3.0       # RNF-01: secondi, nel 95% delle analisi
SPIEGAZIONE_MASSIMA = 10.0       # RNF-02: secondi
ATTESA_MASSIMA_SPIEGAZIONE = 20  # secondi: oltre, la spiegazione conta come "non arrivata" (come nella pagina)
TEMPO_MASSIMO_RICHIESTA = 30     # secondi: una richiesta senza risposta entro questo tempo è un errore

CARTELLA_RISULTATI = Path(__file__).resolve().parent.parent / "docs" / "prove_di_carico"

# Contenuti da analizzare: link e messaggi inventati, alcuni normali e alcuni "da truffa".
# Il server non apre mai i link (RNF-13): li esamina solo come testo, quindi la prova è innocua.
ESEMPI = [
    {"url": "https://www.poste.it/"},
    {"url": "http://poste-italiane.verifica-conto-sicuro.xyz/login"},
    {"url": "https://www.amazon.it/gp/css/order-history"},
    {"url": "http://amaz0n-rimborso.top/conferma?id=88123"},
    {"url": "https://www.inps.it/it/it.html"},
    {"testo": "Gentile cliente, il suo conto è stato sospeso per attività sospette. "
              "Acceda entro 24 ore per evitare il blocco definitivo."},
    {"testo": "Ciao, ci vediamo domani alle 18 davanti alla biblioteca per studiare insieme?"},
    {"testo": "Il tuo pacco è in giacenza: paga 1,99 euro di spese di spedizione per riceverlo."},
    {"testo": "Promemoria: la lezione di giovedì è spostata in aula 3. A presto."},
    {"url": "http://bit.ly/3xYz12", "testo": "Hai vinto un buono da 500 euro! Riscattalo subito qui."},
    {"url": "https://www.inps.it/", "testo": "Per informazioni sulla tua domanda consulta il sito ufficiale."},
    {"testo": "Scrivi a mario.rossi@example.com o chiama il 333 1234567 per confermare l'appuntamento."},
]


# ---------------------------------------------------------------- Il "browser" simulato

class Browser:
    """Un browser simulato: tiene i suoi cookie, quindi ha la sua sessione su URLearn.

    contesto_ssl serve solo per HTTPS: dice di quali certificati fidarsi.
    """

    def __init__(self, indirizzo: str, contesto_ssl: ssl.SSLContext | None = None):
        self.indirizzo = indirizzo.rstrip("/")
        gestori = [
            urllib.request.ProxyHandler({}),   # il server è sul nostro computer: niente proxy di rete
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        ]
        if contesto_ssl is not None:
            gestori.append(urllib.request.HTTPSHandler(context=contesto_ssl))
        self._apri = urllib.request.build_opener(*gestori).open

    def chiedi(self, metodo: str, percorso: str, dati: dict | None = None) -> tuple[int, dict | None]:
        """Fa una richiesta al server: restituisce (codice HTTP, risposta JSON).

        Il codice è 0 se il server non ha risposto affatto (spento, irraggiungibile, troppo lento).
        """
        corpo = json.dumps(dati).encode("utf-8") if dati is not None else None
        intestazioni = {"Content-Type": "application/json"} if corpo else {}
        richiesta = urllib.request.Request(self.indirizzo + percorso, data=corpo, method=metodo,
                                           headers=intestazioni)
        try:
            with self._apri(richiesta, timeout=TEMPO_MASSIMO_RICHIESTA) as risposta:
                return risposta.status, _leggi_json(risposta.read())
        except urllib.error.HTTPError as errore:   # il server ha risposto, ma con un errore (es. 429)
            with errore:
                return errore.code, _leggi_json(errore.read())
        except OSError:                             # nessuna risposta: server spento o troppo lento
            return 0, None


def _leggi_json(contenuto: bytes) -> dict | None:
    try:
        return json.loads(contenuto) if contenuto else None
    except ValueError:
        return None


# ---------------------------------------------------------------- Un giro di una persona

def un_giro(browser: Browser, esempio: dict, intervallo: float) -> dict:
    """Un'analisi completa, come la farebbe una persona. Restituisce le misure del giro."""
    misura = {"ora": datetime.now().isoformat(timespec="seconds"),
              "contenuto": " e ".join(chiave for chiave in ("url", "testo") if chiave in esempio)}
    partenza = time.perf_counter()

    # 1. L'analisi: il tempo fino al verdetto è quello di RNF-01
    codice, risultato = browser.chiedi("POST", "/api/analyses", {**esempio, "forza_nuova": True})
    misura["verdetto_secondi"] = round(time.perf_counter() - partenza, 3)
    if codice != 200 or not risultato or "id" not in risultato:
        misura["errore"] = _descrivi_errore("analisi", codice, risultato)
        return misura
    misura["verdetto"] = risultato.get("verdetto")

    # 2. La spiegazione: la chiediamo finché non è pronta. Il tempo, contato da quando si è premuto
    #    "Analizza", è quello di RNF-02.
    while True:
        codice, spiegazione = browser.chiedi("GET", f"/api/analyses/{risultato['id']}/spiegazione")
        trascorso = time.perf_counter() - partenza
        if codice != 200 or not spiegazione:
            misura["errore"] = _descrivi_errore("spiegazione", codice, spiegazione)
            return misura
        if spiegazione.get("stato") != "in_preparazione":
            misura["spiegazione_secondi"] = round(trascorso, 3)
            misura["spiegazione"] = spiegazione.get("fonte") or spiegazione.get("stato")
            break
        if trascorso > ATTESA_MASSIMA_SPIEGAZIONE:
            misura["spiegazione_secondi"] = None
            misura["spiegazione"] = "non arrivata"
            break
        time.sleep(intervallo)

    # 3. La cronologia, come chi va a rivedere le analisi
    codice, pagina = browser.chiedi("GET", "/api/history?per_pagina=5")
    if codice != 200:
        misura["errore"] = _descrivi_errore("cronologia", codice, pagina)
    return misura


def _descrivi_errore(dove: str, codice: int, risposta: dict | None) -> str:
    if codice == 0:
        return f"{dove}: il server non ha risposto"
    messaggio = (risposta or {}).get("errore")
    return f"{dove}: codice {codice}" + (f" ({messaggio})" if messaggio else "")


def persona(numero: int, nuovo_browser, partenza: threading.Barrier, durata: float,
            pausa: tuple[float, float], intervallo: float, misure: list, lucchetto: threading.Lock):
    """Una persona simulata: ripete il giro finché la prova non finisce, poi svuota la sua cronologia."""
    casuale = random.Random(numero)          # ognuna sceglie diversamente, ma la prova è ripetibile
    browser = nuovo_browser()
    partenza.wait(timeout=60)                # tutte le persone partono nello stesso istante
    fine = time.monotonic() + durata
    while time.monotonic() < fine:
        try:
            misura = un_giro(browser, casuale.choice(ESEMPI), intervallo)
        except Exception as errore:          # noqa: BLE001 - un imprevisto conta come errore, non ferma la prova
            misura = {"verdetto_secondi": None, "errore": f"imprevisto nella prova: {errore!r}"}
        misura["persona"] = numero
        with lucchetto:
            misure.append(misura)
        attesa = casuale.uniform(*pausa)     # il tempo per leggere il risultato
        if time.monotonic() + attesa >= fine:
            break
        time.sleep(attesa)
    browser.chiedi("DELETE", "/api/history")


# ---------------------------------------------------------------- I conti

def percentile(valori: list[float], percento: float) -> float | None:
    """Il valore entro cui sta il "percento"% dei valori (metodo del "rango più vicino").

    Si mettono i tempi in fila dal più veloce al più lento e si prende quello che sta al 95% della
    fila. Esempio: con 20 tempi, il 95° percentile è il 19° (perché il 95% di 20 è 19).
    """
    if not valori:
        return None
    ordinati = sorted(valori)
    posizione = max(1, math.ceil(percento / 100 * len(ordinati)))
    return ordinati[posizione - 1]


def riassumi(misure: list[dict]) -> dict:
    riuscite = [m for m in misure if "errore" not in m]
    verdetti = [m["verdetto_secondi"] for m in riuscite]
    spiegazioni = [m["spiegazione_secondi"] for m in riuscite if m.get("spiegazione_secondi") is not None]
    return {
        "analisi": len(misure),
        "errori": len(misure) - len(riuscite),
        "primo_errore": next((m["errore"] for m in misure if "errore" in m), None),
        "verdetto_mediana": statistics.median(verdetti) if verdetti else None,
        "verdetto_p95": percentile(verdetti, 95),
        "verdetto_massimo": max(verdetti, default=None),
        "spiegazione_mediana": statistics.median(spiegazioni) if spiegazioni else None,
        "spiegazione_p95": percentile(spiegazioni, 95),
        "spiegazione_massimo": max(spiegazioni, default=None),
        "spiegazioni_non_arrivate": sum(1 for m in riuscite if m.get("spiegazione") == "non arrivata"),
        "spiegazioni_assistente": sum(1 for m in riuscite if m.get("spiegazione") == "assistente IA"),
        "spiegazioni_automatiche": sum(1 for m in riuscite if m.get("spiegazione") == "testo automatico"),
    }


def controlla_requisiti(riassunto: dict, utenti: int) -> list[dict]:
    """Confronta le misure con i limiti dei requisiti (prova con tutte le persone insieme)."""
    p95 = riassunto["verdetto_p95"]
    rnf01 = p95 is not None and p95 <= VERDETTO_P95_MASSIMO
    piu_lenta = riassunto["spiegazione_massimo"]
    rnf02 = (riassunto["analisi"] > riassunto["errori"] and riassunto["spiegazioni_non_arrivate"] == 0
             and piu_lenta is not None and piu_lenta <= SPIEGAZIONE_MASSIMA)
    rnf03 = riassunto["analisi"] > 0 and riassunto["errori"] == 0 and rnf01 and rnf02
    return [
        {"requisito": "RNF-01", "superato": rnf01,
         "dettaglio": f"verdetto entro 3 s nel 95% delle analisi: P95 = {_secondi(p95)}"},
        {"requisito": "RNF-02", "superato": rnf02,
         "dettaglio": f"spiegazione entro 10 s: la più lenta {_secondi(piu_lenta)}"
                      + (f", {riassunto['spiegazioni_non_arrivate']} non arrivate"
                         if riassunto["spiegazioni_non_arrivate"] else "")},
        {"requisito": "RNF-03", "superato": rnf03,
         "dettaglio": f"{utenti} persone insieme: {riassunto['errori']} errori su {riassunto['analisi']} analisi"},
    ]


def _secondi(valore: float | None) -> str:
    return "-" if valore is None else f"{valore:.2f} s".replace(".", ",")


# ---------------------------------------------------------------- La prova

def prova_di_riferimento(nuovo_browser, quante: int, intervallo: float) -> list[dict]:
    """Una persona sola fa alcune analisi una dopo l'altra: sono i tempi "a server tranquillo"."""
    browser = nuovo_browser()
    misure = []
    for numero in range(quante):
        misura = un_giro(browser, ESEMPI[numero % len(ESEMPI)], intervallo)
        misure.append(misura)
        if "errore" in misura:
            break                            # se il server ha un problema è inutile continuare
    browser.chiedi("DELETE", "/api/history")
    return misure


def prova_con_tutti(nuovo_browser, utenti: int, durata: float, pausa: tuple[float, float],
                    intervallo: float, avanzamento=print) -> list[dict]:
    misure, lucchetto = [], threading.Lock()
    partenza = threading.Barrier(utenti)
    persone = [threading.Thread(target=persona, daemon=True,
                                args=(numero, nuovo_browser, partenza, durata, pausa, intervallo, misure, lucchetto))
               for numero in range(1, utenti + 1)]
    for p in persone:
        p.start()
    inizio, ultimo_avviso = time.monotonic(), 0.0
    while any(p.is_alive() for p in persone):
        time.sleep(0.2)
        trascorsi = time.monotonic() - inizio
        if trascorsi - ultimo_avviso >= 15:   # ogni 15 secondi diciamo a che punto siamo
            ultimo_avviso = trascorsi
            with lucchetto:
                errori = sum(1 for m in misure if "errore" in m)
                avanzamento(f"  ... {trascorsi:.0f} s su {durata:.0f}: {len(misure)} analisi, {errori} errori")
    return misure


def versione_tls(indirizzo: str, contesto_ssl: ssl.SSLContext | None = None) -> str | None:
    """Con HTTPS: la versione di TLS concordata con il server (RNF-12 chiede almeno TLS 1.2).

    Per un indirizzo http:// restituisce None.
    """
    parti = urllib.parse.urlsplit(indirizzo)
    if parti.scheme != "https":
        return None
    contesto = contesto_ssl or ssl.create_default_context()
    with socket.create_connection((parti.hostname, parti.port or 443), timeout=10) as connessione:
        with contesto.wrap_socket(connessione, server_hostname=parti.hostname) as cifrata:
            return cifrata.version()


def stampa_tabella(riferimento: dict | None, carico: dict, utenti: int) -> None:
    colonne = ([("1 persona", riferimento)] if riferimento else []) + [(f"{utenti} persone", carico)]

    def riga(titolo, valore):
        print(f"{titolo:<42}" + "".join(f"{valore(r):>14}" for _, r in colonne))

    def su(chiave):
        return lambda r: f"{r[chiave]} su {r['analisi'] - r['errori']}"

    print(f"{'':<42}" + "".join(f"{nome:>14}" for nome, _ in colonne))
    riga("Analisi fatte", lambda r: str(r["analisi"]))
    riga("Errori", lambda r: str(r["errori"]))
    riga("Verdetto: tempo tipico (mediana)", lambda r: _secondi(r["verdetto_mediana"]))
    riga("Verdetto: 95° percentile (P95)", lambda r: _secondi(r["verdetto_p95"]))
    riga("Verdetto: il più lento", lambda r: _secondi(r["verdetto_massimo"]))
    riga("Spiegazione: tempo tipico (mediana)", lambda r: _secondi(r["spiegazione_mediana"]))
    riga("Spiegazione: la più lenta", lambda r: _secondi(r["spiegazione_massimo"]))
    riga("Spiegazioni scritte dall'assistente IA", su("spiegazioni_assistente"))
    riga("Spiegazioni automatiche (di riserva)", su("spiegazioni_automatiche"))


def leggi_argomenti(argomenti=None) -> argparse.Namespace:
    analizzatore = argparse.ArgumentParser(description="Prova di carico di URLearn (RNF-01, RNF-02, RNF-03).")
    analizzatore.add_argument("--indirizzo", default="http://127.0.0.1:8000", help="dove risponde il server")
    analizzatore.add_argument("--utenti", type=int, default=10, help="quante persone simulate insieme")
    analizzatore.add_argument("--durata", type=float, default=180, help="secondi della prova con tutte le persone")
    analizzatore.add_argument("--riferimento", type=int, default=5,
                              help="analisi della prova con una persona sola (0 = non farla)")
    analizzatore.add_argument("--pausa", type=float, nargs=2, default=(10, 20), metavar=("MIN", "MAX"),
                              help="secondi di lettura tra un'analisi e l'altra")
    analizzatore.add_argument("--intervallo", type=float, default=0.5,
                              help="ogni quanti secondi chiedere se la spiegazione è pronta")
    analizzatore.add_argument("--cartella", type=Path, default=CARTELLA_RISULTATI, help="dove salvare i risultati")
    analizzatore.add_argument("--certificato", type=Path,
                              help="(HTTPS) il certificato dell'autorità di cui fidarsi, es. caddy-root.crt")
    valori = analizzatore.parse_args(argomenti)
    if valori.utenti < 1 or valori.durata <= 0 or valori.riferimento < 0 or valori.pausa[0] > valori.pausa[1]:
        analizzatore.error("controlla i valori: almeno 1 persona, durata positiva, pausa MIN non maggiore di MAX")
    if valori.certificato and not valori.certificato.is_file():
        analizzatore.error(f"il file del certificato non esiste: {valori.certificato}")
    return valori


def main(argomenti=None) -> int:
    opzioni = leggi_argomenti(argomenti)
    print("=" * 76)
    print("PROVA DI CARICO DI URLEARN")
    print("=" * 76)

    contesto_ssl = ssl.create_default_context(cafile=opzioni.certificato) if opzioni.certificato else None

    def nuovo_browser():
        return Browser(opzioni.indirizzo, contesto_ssl)

    try:
        tls = versione_tls(opzioni.indirizzo, contesto_ssl)
    except ssl.SSLCertVerificationError as errore:
        print(f"Il certificato di {opzioni.indirizzo} non è tra quelli di cui il computer si fida "
              f"(motivo: {errore.verify_message}).")
        print("Installa il certificato di Caddy (istruzioni della Tappa 10c) oppure indicalo con --certificato.")
        return 2
    except OSError:
        tls = None                           # il server non risponde: lo diciamo subito qui sotto

    controllo = nuovo_browser()
    codice, _ = controllo.chiedi("GET", "/api/health")
    if codice != 200:
        print(f"Il server non risponde su {opzioni.indirizzo}.")
        print("Avvialo in un'altra finestra con:  python -m uvicorn backend.main:app")
        return 2
    _, schema = controllo.chiedi("GET", "/openapi.json")
    versione = ((schema or {}).get("info") or {}).get("version", "sconosciuta")
    print(f"Server: {opzioni.indirizzo} (versione {versione})")
    if tls:
        print(f"Connessione cifrata con {tls} (RNF-12: almeno TLS 1.2)")

    riferimento = None
    if opzioni.riferimento:
        print(f"\n1) Prova di riferimento: 1 persona, {opzioni.riferimento} analisi una dopo l'altra...")
        misure_riferimento = prova_di_riferimento(nuovo_browser, opzioni.riferimento, opzioni.intervallo)
        riferimento = riassumi(misure_riferimento)
        if riferimento["errori"]:
            print(f"   Errore già con una persona sola: {riferimento['primo_errore']}")
            print("   Controlla il server (i modelli sono caricati?) e riprova.")
            return 2
    else:
        misure_riferimento = []

    print(f"\n2) Prova con {opzioni.utenti} persone insieme per {opzioni.durata:.0f} secondi...")
    misure = prova_con_tutti(nuovo_browser, opzioni.utenti, opzioni.durata,
                             tuple(opzioni.pausa), opzioni.intervallo)
    carico = riassumi(misure)
    requisiti = controlla_requisiti(carico, opzioni.utenti)

    print("\n" + "-" * 76)
    stampa_tabella(riferimento, carico, opzioni.utenti)
    print("-" * 76)
    print(f"REQUISITI (con {opzioni.utenti} persone insieme)")
    for r in requisiti:
        print(f"  {r['requisito']}  {'SUPERATO    ' if r['superato'] else 'NON SUPERATO'}  {r['dettaglio']}")
    if carico["primo_errore"]:
        print(f"\nPrimo errore incontrato: {carico['primo_errore']}")
    if carico["analisi"] > carico["errori"] and carico["spiegazioni_assistente"] == 0:
        print("\nATTENZIONE: nessuna spiegazione è stata scritta dall'assistente IA.")
        print("Ollama è acceso? Si può controllare con:  ollama list")

    opzioni.cartella.mkdir(parents=True, exist_ok=True)
    file = opzioni.cartella / f"prova_{datetime.now():%Y-%m-%d_%H-%M-%S}.json"
    file.write_text(json.dumps({
        "data": datetime.now().isoformat(timespec="seconds"),
        "server": opzioni.indirizzo,
        "versione": versione,
        "tls": tls,
        "impostazioni": {"utenti": opzioni.utenti, "durata_secondi": opzioni.durata,
                         "analisi_di_riferimento": opzioni.riferimento, "pausa_secondi": list(opzioni.pausa),
                         "intervallo_secondi": opzioni.intervallo},
        "requisiti": requisiti,
        "riferimento": {"riassunto": riferimento, "misure": misure_riferimento},
        "carico": {"riassunto": carico, "misure": misure},
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nRisultati salvati in: {file}")
    return 0 if all(r["superato"] for r in requisiti) else 1


if __name__ == "__main__":
    sys.exit(main())
