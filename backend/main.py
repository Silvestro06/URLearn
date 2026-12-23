import math
import mimetypes
import os
import threading
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend import database as db
from backend import sicurezza
from backend.cronologia import fattori_da_salvare, risultato_salvato
from backend.ml import analisi_combinata
from backend.ml.analizzatore_testo import carica_modello_testo
from backend.ml.analizzatore_url import ModelloNonDisponibile, carica_modello
from backend.ml.mascheramento import descrivi_dati_nascosti
from backend.ml.spiegazione_llm import genera_spiegazione, riscalda_llm
from backend.schemas import (
    EsitoSvuotamento,
    PaginaCronologia,
    RichiestaAnalisi,
    RisultatoAnalisi,
    SpiegazioneAssistente,
)

CARTELLA_FRONTEND = Path(__file__).parent.parent / "frontend"

NOME_COOKIE = "urlearn_sessione"
DURATA_COOKIE = 90 * 24 * 60 * 60  # 90 giorni, in secondi
COOKIE_SICURO = os.getenv("URLEARN_COOKIE_SECURE", "false").lower() == "true"

INTERVALLO_PULIZIA = 60 * 60  # ogni quanto cancellare i dati scaduti: un'ora, in secondi

NON_TROVATA = {"errore": "Analisi non trovata."}


def pulizia_periodica(stop: threading.Event):
    """RNF-16: cancella i dati più vecchi di 90 giorni, all'avvio e poi una volta ogni ora.

    Gira in un thread separato, così non rallenta le risposte. "stop" è un interruttore:
    quando il server si spegne lo accendiamo, e il ciclo finisce subito invece di aspettare l'ora.
    """
    while True:
        try:
            eliminate = db.elimina_scadute()
            if eliminate["analisi"] or eliminate["sessioni"]:
                print(f"Pulizia automatica: eliminate {eliminate['analisi']} analisi e "
                      f"{eliminate['sessioni']} sessioni più vecchie di {db.GIORNI_CONSERVAZIONE} giorni")
        except Exception as errore:  # noqa: BLE001 - un errore nella pulizia non deve fermare il server
            print(f"ERRORE nella pulizia automatica: {errore}")
        if stop.wait(INTERVALLO_PULIZIA):  # aspetta un'ora; restituisce True se nel frattempo il server si spegne
            return


@asynccontextmanager
async def ciclo_di_vita(app: FastAPI):
    db.inizializza()  # all'avvio: crea il database se non esiste
    interrotte = db.segna_spiegazioni_interrotte()
    if interrotte:
        print(f"{interrotte} spiegazioni interrotte dal precedente spegnimento del server")
    for carica in (carica_modello, carica_modello_testo):
        try:
            carica()  # carichiamo subito i modelli, così la prima analisi è veloce come le altre
        except ModelloNonDisponibile as errore:
            print(f"ATTENZIONE: {errore}")
    # L'LLM si "riscalda" in sottofondo: il server è subito pronto, senza aspettarlo
    threading.Thread(target=riscalda_llm, daemon=True).start()
    stop = threading.Event()
    threading.Thread(target=pulizia_periodica, args=(stop,), daemon=True).start()
    yield             # qui il server resta acceso e risponde alle richieste
    stop.set()        # il server si sta spegnendo: fermiamo la pulizia periodica


app = FastAPI(
    title="URLearn API",
    description="API per l'analisi di URL e testi sospetti di phishing",
    version="0.10.0",
    lifespan=ciclo_di_vita,
)

# Tappa 10a: ogni richiesta passa dal filtro di sicurezza (intestazioni HTTP, grandezza massima)
app.add_middleware(sicurezza.MiddlewareSicurezza)


@app.exception_handler(RequestValidationError)
async def errori_in_italiano(request: Request, exc: RequestValidationError):
    """Trasforma gli errori di validazione in un messaggio chiaro in italiano."""
    primo = exc.errors()[0]
    if primo.get("type") == "value_error":
        messaggio = primo["msg"].removeprefix("Value error, ")
    else:
        messaggio = "I dati inviati non sono validi. Controlla i campi e riprova."
    return JSONResponse(status_code=422, content={"errore": messaggio})


@app.exception_handler(Exception)
async def errore_imprevisto(request: Request, exc: Exception):
    """Un errore non previsto: all'utente un messaggio chiaro, senza dettagli tecnici del server
    (che aiuterebbero un attaccante). I dettagli completi li scrive uvicorn nel terminale.

    Questa risposta viene preparata "fuori" dal filtro di sicurezza: le intestazioni le aggiungiamo qui.
    """
    return JSONResponse(status_code=500,
                        headers=sicurezza.intestazioni_sicurezza(request.url.path),
                        content={"errore": "Si è verificato un errore imprevisto. Riprova tra poco."})


def indirizzo_client(request: Request) -> str:
    """L'indirizzo IP di chi fa la richiesta (dietro Caddy, nella Tappa 10c, lo passa Caddy stesso)."""
    return request.client.host if request.client else "sconosciuto"


def sessione_corrente(request: Request, response: Response) -> str | None:
    """Riconosce il visitatore dal cookie (RF-18). None se non ha ancora una sessione.

    La sessione nasce solo con la PRIMA ANALISI (vedi analizza): chi apre soltanto le pagine non
    lascia nessuna traccia nel database (RNF-16), e chi cancella i cookie a ogni richiesta non può
    riempire il database di sessioni vuote, perché le analisi hanno un limite al minuto (RNF-14).
    Per chi non ha una sessione il database non trova nulla: cronologia vuota, "Analisi non trovata".

    Il cookie viene RINNOVATO a ogni visita: dura 90 giorni dall'ultima volta che si usa URLearn,
    non dalla prima. Le singole analisi, invece, si cancellano comunque dopo 90 giorni (RNF-16).
    """
    id_sessione = request.cookies.get(NOME_COOKIE)
    if id_sessione is None or not db.sessione_esiste(id_sessione):
        return None
    imposta_cookie(response, id_sessione)
    return id_sessione


def imposta_cookie(response: Response, id_sessione: str) -> None:
    response.set_cookie(
        key=NOME_COOKIE,
        value=id_sessione,
        max_age=DURATA_COOKIE,
        httponly=True,
        samesite="strict",
        secure=COOKIE_SICURO,
    )


@app.get("/api/health", tags=["servizio"])
def health():
    """Controlla che il server sia acceso."""
    return {"stato": "ok", "messaggio": "URLearn è attivo"}


def prepara_spiegazione(id_analisi: int, esito: dict):
    """Eseguita IN SOTTOFONDO, dopo aver già risposto all'utente (RNF-02)."""
    try:
        risultato = genera_spiegazione(esito)
    except Exception as errore:  # noqa: BLE001 - un errore imprevisto non deve lasciare la pagina in attesa
        print(f"ERRORE nella spiegazione dell'analisi {id_analisi}: {errore}")
        risultato = {
            "fonte": "testo automatico",
            "frasi": ["La spiegazione in parole semplici non è disponibile in questo momento."],
            "consiglio": "Nel dubbio, non cliccare e contatta l'azienda o l'ente usando i recapiti ufficiali.",
        }
    db.aggiorna_spiegazione(id_analisi, risultato)


# ---------------------------------------------------------------- Analisi

@app.post("/api/analyses", response_model=RisultatoAnalisi, tags=["analisi"], summary="Analizza un link e/o un testo",
          responses={
              411: {"description": "Richiesta senza lunghezza dichiarata (Content-Length)"},
              413: {"description": "Richiesta troppo grande (oltre 64 KB)"},
              422: {"description": "Dati non validi: il motivo è nel campo \"errore\", in italiano"},
              429: {"description": "Troppe analisi in poco tempo: Retry-After dice quanti secondi aspettare"},
              503: {"description": "I modelli di analisi non sono ancora pronti"},
          })
def analizza(richiesta: RichiestaAnalisi, attivita: BackgroundTasks, request: Request, response: Response,
             id_sessione: str | None = Depends(sessione_corrente)):
    """Analizza un URL e/o un testo (anche insieme, RF-05) e salva il risultato (RF-11).

    0. controlla di non superare il limite di analisi al minuto (RNF-14);
    1. nasconde i dati personali;
    2. se questo visitatore ha GIÀ analizzato lo stesso contenuto, restituisce subito il risultato
       salvato, senza rifare l'analisi (RF-14), a meno che forza_nuova sia true;
    3. altrimenti analizza, salva e risponde SUBITO con il verdetto
       (alla prima analisi di un visitatore nuovo, prima di salvare crea la sua sessione e il cookie);
    4. in sottofondo, chiede la spiegazione all'assistente (si legge poi con GET .../spiegazione).
    """
    attesa = sicurezza.limite_analisi.prova(id_sessione, indirizzo_client(request))
    if attesa:
        return JSONResponse(status_code=429, headers={"Retry-After": str(attesa)},
                            content={"errore": sicurezza.messaggio_attesa(attesa)})

    url, testo, nascosti = analisi_combinata.maschera_input(richiesta.url, richiesta.testo)

    if id_sessione is not None and not richiesta.forza_nuova:
        precedente = db.cerca_analisi_uguale(id_sessione, url, testo)
        if precedente is not None:
            return risultato_salvato(precedente, da_cronologia=True)

    try:
        esito = analisi_combinata.analizza(url, testo)
    except ModelloNonDisponibile:
        return JSONResponse(
            status_code=503,
            content={"errore": "Il servizio di analisi non è ancora pronto. Riprova più tardi."},
        )

    if id_sessione is None:  # la prima analisi di questo visitatore: adesso nasce la sua sessione (RF-18)
        id_sessione = db.crea_sessione()
        imposta_cookie(response, id_sessione)
        sicurezza.limite_analisi.conta_nuova_sessione(id_sessione)

    salvata = db.salva_analisi(
        id_sessione, url, testo, esito["verdetto"], esito["punteggio"],
        fattori=fattori_da_salvare(esito, nascosti),
    )
    attivita.add_task(prepara_spiegazione, salvata["id"], esito)

    return RisultatoAnalisi(
        id=salvata["id"],
        creata_il=salvata["creata_il"],
        url=url,
        testo=testo,
        dati_nascosti=nascosti,
        descrizione_dati_nascosti=descrivi_dati_nascosti(nascosti) if nascosti else None,
        **esito,
    )


@app.get("/api/analyses/{id_analisi}", response_model=RisultatoAnalisi, tags=["analisi"],
         summary="Riapre un'analisi salvata")
def dettaglio_analisi(id_analisi: int, id_sessione: str | None = Depends(sessione_corrente)):
    """Il risultato completo di un'analisi della cronologia, con la spiegazione XAI (RF-13).

    Non rifà l'analisi: mostra ciò che era stato salvato.
    """
    riga = db.leggi_analisi(id_analisi, id_sessione)
    if riga is None:  # non esiste, oppure appartiene a un'altra persona: rispondiamo allo stesso modo
        return JSONResponse(status_code=404, content=NON_TROVATA)
    return risultato_salvato(riga)


@app.delete("/api/analyses/{id_analisi}", status_code=204, tags=["cronologia"], summary="Elimina un'analisi")
def elimina_analisi(id_analisi: int, id_sessione: str | None = Depends(sessione_corrente)):
    """Elimina una singola analisi della cronologia (RF-15). 204 = eliminata, niente da restituire."""
    if not db.elimina_analisi(id_analisi, id_sessione):
        return JSONResponse(status_code=404, content=NON_TROVATA)
    return Response(status_code=204)


@app.get("/api/analyses/{id_analisi}/spiegazione", response_model=SpiegazioneAssistente, tags=["analisi"],
         summary="Spiegazione in parole semplici")
def spiegazione_assistente(id_analisi: int, id_sessione: str | None = Depends(sessione_corrente)):
    """La spiegazione in parole semplici: "in_preparazione" finché l'assistente non ha finito."""
    trovata = db.leggi_spiegazione(id_analisi, id_sessione)
    if trovata is None:  # non esiste, oppure appartiene a un'altra persona: rispondiamo allo stesso modo
        return JSONResponse(status_code=404, content=NON_TROVATA)
    return trovata


# ---------------------------------------------------------------- Cronologia

@app.get("/api/history", response_model=PaginaCronologia, tags=["cronologia"], summary="Cronologia con filtri")
def cronologia(
    verdetto: Literal["Sicuro", "Sospetto", "Pericoloso"] | None = None,
    dal: datetime | None = None,
    al: datetime | None = None,
    pagina: Annotated[int, Query(ge=1)] = 1,
    per_pagina: Annotated[int, Query(ge=1, le=50)] = 10,
    id_sessione: str | None = Depends(sessione_corrente),
):
    """Le analisi del visitatore (solo le sue), dalla più recente, una pagina alla volta (RF-12).

    Filtri facoltativi: verdetto; dal (compreso) e al (escluso), come data e ora ISO 8601,
    per esempio 2026-12-01T00:00:00Z.
    """
    if dal and al and db.in_formato_db(dal) >= db.in_formato_db(al):
        return JSONResponse(status_code=422,
                            content={"errore": "La data di inizio deve venire prima della data di fine."})
    voci, totale = db.cerca_analisi(id_sessione, verdetto, dal, al,
                                    quante=per_pagina, salta=(pagina - 1) * per_pagina)
    return {
        "voci": voci,
        "totale": totale,
        "pagina": pagina,
        "pagine": max(1, math.ceil(totale / per_pagina)),
        "per_pagina": per_pagina,
    }


@app.delete("/api/history", response_model=EsitoSvuotamento, tags=["cronologia"], summary="Svuota la cronologia")
def svuota_cronologia(id_sessione: str | None = Depends(sessione_corrente)):
    """Elimina TUTTE le analisi del visitatore (RF-15, RNF-16: cancellazione su richiesta)."""
    return {"eliminate": db.svuota_cronologia(id_sessione)}


# Su alcuni PC Windows il tipo di questi file è registrato in modo sbagliato, e Python lo legge da lì: il browser
# si rifiuterebbe di usare gli script o di mostrare i disegni. Lo dichiariamo noi, uguale su ogni computer.
for estensione, tipo in {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
                         ".woff2": "font/woff2"}.items():
    mimetypes.add_type(tipo, estensione)

# Deve stare IN FONDO: serve i file del sito (HTML, CSS, JS) per tutti gli altri indirizzi.
app.mount("/", StaticFiles(directory=CARTELLA_FRONTEND, html=True), name="frontend")
