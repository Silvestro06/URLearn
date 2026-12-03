from fastapi import FastAPI

app = FastAPI(
    title="URLearn API",
    description="API per l'analisi di URL e testi sospetti di phishing",
    version="0.1.0",
)


@app.get("/api/health")
def health():
    """Controlla che il server sia acceso."""
    return {"stato": "ok", "messaggio": "URLearn è attivo"}