import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend import database as db
from backend.ml.analizzatore_url import ModelloNonDisponibile, analizza_url, carica_modello
from backend.schemas import RichiestaAnalisi, RisultatoAnalisi, VoceCronologia

CARTELLA_FRONTEND = Path(__file__).parent.parent / "frontend"

NOME_COOKIE = "urlearn_sessione"
DURATA_COOKIE = 90 * 24 * 60 * 60  # 90 giorni, in secondi
COOKIE_SICURO = os.getenv("URLEARN_COOKIE_SECURE", "false").lower() == "true"


@asynccontextmanager
async def ciclo_di_vita(app: FastAPI):
    db.inizializza()  # all'avvio: crea il database se non esiste
    try:
        carica_modello()  # carichiamo subito il modello, così la prima analisi è veloce
    except ModelloNonDisponibile as errore:
        print(f"ATTENZIONE: {errore}")
    yield             # qui il server resta acceso e risponde alle richieste


app = FastAPI(
    title="URLearn API",
    description="API per l'analisi di URL e testi sospetti di phishing",
    version="0.3.0",
    lifespan=ciclo_di_vita,
)


@app.exception_handler(RequestValidationError)
async def errori_in_italiano(request: Request, exc: RequestValidationError):
    """Trasforma gli errori di validazione in un messaggio chiaro in italiano."""
    primo = exc.errors()[0]
    if primo.get("type") == "value_error":
        messaggio = primo["msg"].removeprefix("Value error, ")
    else:
        messaggio = "I dati inviati non sono validi. Controlla i campi e riprova."
    return JSONResponse(status_code=422, content={"errore": messaggio})


def sessione_corrente(request: Request, response: Response) -> str:
    """Riconosce il visitatore dal cookie; se è nuovo, gli crea una sessione (RF-18)."""
    id_sessione = request.cookies.get(NOME_COOKIE)
    if id_sessione is None or not db.sessione_esiste(id_sessione):
        id_sessione = db.crea_sessione()
        response.set_cookie(
            key=NOME_COOKIE,
            value=id_sessione,
            max_age=DURATA_COOKIE,
            httponly=True,
            samesite="strict",
            secure=COOKIE_SICURO,
        )
    return id_sessione


@app.get("/api/health")
def health():
    """Controlla che il server sia acceso."""
    return {"stato": "ok", "messaggio": "URLearn è attivo"}


@app.post("/api/analyses", response_model=RisultatoAnalisi)
def analizza(richiesta: RichiestaAnalisi, id_sessione: str = Depends(sessione_corrente)):
    """Analizza un URL e/o un testo e salva il risultato."""
    segnali, avviso = [], None

    if richiesta.url:
        try:
            esito = analizza_url(richiesta.url)
        except ModelloNonDisponibile:
            return JSONResponse(
                status_code=503,
                content={"errore": "Il servizio di analisi non è ancora pronto. Riprova più tardi."},
            )
        verdetto, punteggio, segnali = esito["verdetto"], esito["punteggio"], esito["segnali"]
        if richiesta.testo:
            avviso = "Per ora è stato analizzato solo l'indirizzo: l'analisi del testo arriverà presto."
    else:
        # Alla Tappa 5 qui arriverà il modello per i testi
        verdetto, punteggio = "Sospetto", 50
        avviso = "Risposta di prova: l'analisi del testo non è ancora disponibile."

    salvata = db.salva_analisi(
        id_sessione, richiesta.url, richiesta.testo, verdetto, punteggio, fattori=segnali
    )

    return RisultatoAnalisi(
        id=salvata["id"],
        creata_il=salvata["creata_il"],
        verdetto=verdetto,
        punteggio=punteggio,
        url=richiesta.url,
        testo=richiesta.testo,
        segnali=segnali,
        avviso=avviso,
    )


@app.get("/api/history", response_model=list[VoceCronologia])
def cronologia(id_sessione: str = Depends(sessione_corrente)):
    """Le ultime 20 analisi del visitatore (solo le sue)."""
    return db.ultime_analisi(id_sessione)


# Deve stare IN FONDO: serve i file del sito (HTML, CSS, JS) per tutti gli altri indirizzi.
app.mount("/", StaticFiles(directory=CARTELLA_FRONTEND, html=True), name="frontend")
