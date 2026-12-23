# Immagine del server di URLearn (Tappa 10c).
# Non serve usarla a mano: la costruisce e la avvia "docker compose" (vedi compose.yaml).
# ATTENZIONE: i modelli addestrati (ml/models/*.joblib) devono essere nella cartella del progetto,
# perché non sono su GitHub.

FROM python:3.12-slim

# PYTHONDONTWRITEBYTECODE, PYTHONUNBUFFERED: niente file .pyc, e i messaggi compaiono subito nei log.
# HF_HOME: dove viene salvato il modello di embedding scaricato durante la costruzione.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/app/.cache/huggingface

WORKDIR /app

# LightGBM (il modello degli indirizzi) ha bisogno della libreria di sistema OpenMP (libgomp)
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Un utente senza privilegi: il server non gira come amministratore del contenitore
RUN useradd --create-home --uid 1000 urlearn \
    && mkdir -p /app/data /app/.cache \
    && chown urlearn:urlearn /app/data /app/.cache

# 1. Le librerie, in un passo a parte: Docker lo riusa finché requirements.txt non cambia.
#    PyTorch nella versione "solo processore": la scheda video serve all'assistente IA (Ollama),
#    mentre il modello di embedding è piccolo e va benissimo sul processore.
COPY requirements.txt .
RUN pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu

USER urlearn

# 2. I modelli addestrati e il modello di embedding, scaricato ADESSO: dopo, il server
#    funziona anche senza Internet
COPY ml/models/ ml/models/
COPY strumenti/prepara_docker.py strumenti/
RUN python strumenti/prepara_docker.py

# 3. Il codice del server e le pagine del sito
COPY backend/ backend/
COPY frontend/ frontend/

# Da qui in poi niente download da Hugging Face: il modello è già nell'immagine
ENV HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

EXPOSE 8000

# Docker controlla ogni 30 secondi che il server risponda: lo stato si vede con "docker compose ps"
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"

# --proxy-headers e --forwarded-allow-ips: il server crede a Caddy sull'indirizzo IP di chi si
#   collega (serve al limite di analisi per indirizzo, RNF-14). Solo Caddy raggiunge il server.
# --no-access-log: il server non scrive nei log gli indirizzi IP dei visitatori (RNF-16).
# --no-server-header: le risposte non dicono che dietro c'è uvicorn (Python): dall'esterno si vede
#   solo Caddy, la porta d'ingresso. Un'informazione in meno per chi cerca punti deboli.
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log", "--no-server-header"]
