from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.schemas import RichiestaAnalisi, RisultatoAnalisi

app = FastAPI(
    title="URLearn API",
    description="API per l'analisi di URL e testi sospetti di phishing",
    version="0.2.0",
)

CARTELLA_FRONTEND = Path(__file__).parent.parent / "frontend"


@app.exception_handler(RequestValidationError)
async def errori_in_italiano(request: Request, exc: RequestValidationError):
    """Trasforma gli errori di validazione in un messaggio chiaro in italiano."""
    primo = exc.errors()[0]
    if primo.get("type") == "value_error":
        messaggio = primo["msg"].removeprefix("Value error, ")
    else:
        messaggio = "I dati inviati non sono validi. Controlla i campi e riprova."
    return JSONResponse(status_code=422, content={"errore": messaggio})


@app.get("/api/health")
def health():
    """Controlla che il server sia acceso."""
    return {"stato": "ok", "messaggio": "URLearn è attivo"}


@app.post("/api/analyses", response_model=RisultatoAnalisi)
def analizza(richiesta: RichiestaAnalisi):
    """Analizza un URL e/o un testo. PER ORA restituisce una risposta di prova."""
    return RisultatoAnalisi(
        verdetto="Sospetto",
        punteggio=50,
        url=richiesta.url,
        testo=richiesta.testo,
        avviso="Risposta di prova: il modello di intelligenza artificiale non è ancora collegato.",
    )


# Deve stare IN FONDO: serve i file del sito (HTML, CSS, JS) per tutti gli altri indirizzi.
app.mount("/", StaticFiles(directory=CARTELLA_FRONTEND, html=True), name="frontend")