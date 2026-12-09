import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend import database as db
from backend.ml import analisi_combinata
from backend.ml.analizzatore_testo import carica_modello_testo
from backend.ml.analizzatore_url import ModelloNonDisponibile, carica_modello
from backend.ml.mascheramento import descrivi_dati_nascosti
from backend.ml.spiegazione_llm import genera_spiegazione, riscalda_llm
from backend.schemas import RichiestaAnalisi, RisultatoAnalisi, SpiegazioneAssistente, VoceCronologia

CARTELLA_FRONTEND = Path(__file__).parent.parent / "frontend"

NOME_COOKIE = "urlearn_sessione"
DURATA_COOKIE = 90 * 24 * 60 * 60  # 90 giorni, in secondi
COOKIE_SICURO = os.getenv("URLEARN_COOKIE_SECURE", "false").lower() == "true"


@asynccontextmanager
async def ciclo_di_vita(app: FastAPI):
    db.inizializza()  # all'avvio: crea il database se non esiste
    for carica in (carica_modello, carica_modello_testo):
        try:
            carica()  # carichiamo subito i modelli, così la prima analisi è veloce come le altre
        except ModelloNonDisponibile as errore:
            print(f"ATTENZIONE: {errore}")
    # L'LLM si "riscalda" in sottofondo: il server è subito pronto, senza aspettarlo
    threading.Thread(target=riscalda_llm, daemon=True).start()
    yield             # qui il server resta acceso e risponde alle richieste


app = FastAPI(
    title="URLearn API",
    description="API per l'analisi di URL e testi sospetti di phishing",
    version="0.7.0",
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


@app.post("/api/analyses", response_model=RisultatoAnalisi)
def analizza(richiesta: RichiestaAnalisi, attivita: BackgroundTasks,
             id_sessione: str = Depends(sessione_corrente)):
    """Analizza un URL e/o un testo (anche insieme, RF-05) e salva il risultato.

    1. nasconde i dati personali; 2. analizza; 3. salva; 4. risponde SUBITO con il verdetto;
    5. in sottofondo, chiede la spiegazione all'assistente (si legge poi con GET .../spiegazione).
    """
    try:
        esito, url, testo, nascosti = analisi_combinata.analizza_con_privacy(richiesta.url, richiesta.testo)
    except ModelloNonDisponibile:
        return JSONResponse(
            status_code=503,
            content={"errore": "Il servizio di analisi non è ancora pronto. Riprova più tardi."},
        )

    salvata = db.salva_analisi(
        id_sessione, url, testo, esito["verdetto"], esito["punteggio"],
        fattori={"segnali": esito["segnali"], "spiegazione": esito["spiegazione"]},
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


@app.get("/api/analyses/{id_analisi}/spiegazione", response_model=SpiegazioneAssistente)
def spiegazione_assistente(id_analisi: int, id_sessione: str = Depends(sessione_corrente)):
    """La spiegazione in parole semplici: "in_preparazione" finché l'assistente non ha finito."""
    trovata = db.leggi_spiegazione(id_analisi, id_sessione)
    if trovata is None:  # non esiste, oppure appartiene a un'altra persona: rispondiamo allo stesso modo
        return JSONResponse(status_code=404, content={"errore": "Analisi non trovata."})
    return trovata


@app.get("/api/history", response_model=list[VoceCronologia])
def cronologia(id_sessione: str = Depends(sessione_corrente)):
    """Le ultime 20 analisi del visitatore (solo le sue)."""
    return db.ultime_analisi(id_sessione)


# Deve stare IN FONDO: serve i file del sito (HTML, CSS, JS) per tutti gli altri indirizzi.
app.mount("/", StaticFiles(directory=CARTELLA_FRONTEND, html=True), name="frontend")
