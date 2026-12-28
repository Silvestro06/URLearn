"""Test delle API (Tappe 8 e 10a), con il vero server FastAPI e richieste HTTP simulate.

Servono fastapi e httpx (python -m pip install httpx): se mancano, questi test vengono saltati.
L'analisi vera e l'assistente IA sono sostituiti da versioni finte e velocissime: qui controlliamo
la cronologia (salvataggio, filtri, pagine, eliminazione, controllo preventivo), non i modelli.
"""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from backend import database as db  # noqa: E402
from backend import main  # noqa: E402
from backend import sicurezza  # noqa: E402
from backend.ml import analisi_combinata  # noqa: E402


def analisi_finta(url, testo):
    """Al posto dei modelli: "truffa" nel link o nel testo = Pericoloso, altrimenti Sicuro."""
    pericoloso = "truffa" in (url or "") + (testo or "")
    punteggio = 90 if pericoloso else 10
    return {
        "punteggio": punteggio,
        "verdetto": "Pericoloso" if pericoloso else "Sicuro",
        "punteggio_url": punteggio if url else None,
        "punteggio_testo": punteggio if testo else None,
        "segnali": [{"id": "prova", "punti": 0, "descrizione": "Segnale di prova", "origine": "testo"}],
        "spiegazione": {"url": [], "testo": None, "bonus_concordanza": False},
    }


def spiegazione_finta(esito):
    return {"fonte": "testo automatico", "frasi": ["Frase di prova."], "consiglio": "Consiglio di prova."}


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "PERCORSO_DB", tmp_path / "prova.db")
    monkeypatch.setattr(analisi_combinata, "analizza", analisi_finta)
    monkeypatch.setattr(main, "genera_spiegazione", spiegazione_finta)
    # Un limite "largo" e nuovo per ogni test: alcuni test fanno molte analisi di fila
    monkeypatch.setattr(sicurezza, "limite_analisi", sicurezza.LimiteAnalisi(per_sessione=100, per_indirizzo=100))
    db.inizializza()
    return main.app


def sessioni_nel_database() -> int:
    with db.connessione() as conn:
        return conn.execute("SELECT COUNT(*) FROM sessioni").fetchone()[0]


def analizza(client, **dati):
    risposta = client.post("/api/analyses", json=dati)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


# Ogni TestClient ha i SUOI cookie: è come un browser diverso, cioè un visitatore diverso.

def test_salva_riapre_ed_elimina(server):                       # RF-11, RF-13, RF-15
    client = TestClient(server)
    nuova = analizza(client, url="https://truffa-esempio.com/login")
    assert nuova["verdetto"] == "Pericoloso" and nuova["da_cronologia"] is False

    pagina = client.get("/api/history").json()
    assert pagina["totale"] == 1 and pagina["voci"][0]["id"] == nuova["id"]

    dettaglio = client.get(f"/api/analyses/{nuova['id']}")
    assert dettaglio.status_code == 200
    assert dettaglio.json()["verdetto"] == "Pericoloso"
    assert dettaglio.json()["segnali"][0]["descrizione"] == "Segnale di prova"
    assert dettaglio.json()["spiegazione_llm_stato"] == "pronta"  # il compito in sottofondo è già finito

    assert client.delete(f"/api/analyses/{nuova['id']}").status_code == 204
    assert client.get(f"/api/analyses/{nuova['id']}").status_code == 404
    assert client.get("/api/history").json()["totale"] == 0


def test_controllo_preventivo_e_analizza_di_nuovo(server):     # RF-14
    client = TestClient(server)
    prima = analizza(client, url="https://www.esempio.it")
    seconda = analizza(client, url="https://www.esempio.it")
    assert seconda["da_cronologia"] is True and seconda["id"] == prima["id"]   # nessuna nuova analisi

    terza = analizza(client, url="https://www.esempio.it", forza_nuova=True)
    assert terza["da_cronologia"] is False and terza["id"] != prima["id"]

    con_testo = analizza(client, url="https://www.esempio.it", testo="Ci vediamo domani alle cinque.")
    assert con_testo["da_cronologia"] is False      # stesso link ma con un testo: è un contenuto diverso
    assert client.get("/api/history").json()["totale"] == 3


def test_ogni_visitatore_vede_solo_le_sue_analisi(server):     # RF-18
    anna, bruno = TestClient(server), TestClient(server)
    sua = analizza(anna, url="https://www.esempio.it")

    assert bruno.get("/api/history").json()["totale"] == 0
    assert bruno.get(f"/api/analyses/{sua['id']}").status_code == 404
    assert bruno.delete(f"/api/analyses/{sua['id']}").status_code == 404
    assert bruno.delete("/api/history").json() == {"eliminate": 0}
    assert analizza(bruno, url="https://www.esempio.it")["da_cronologia"] is False
    assert anna.get("/api/history").json()["totale"] == 1      # quella di Anna è ancora lì


def test_filtri_e_pagine(server):                              # RF-12
    client = TestClient(server)
    for numero in range(12):   # 0, 3, 6 e 9 contengono "truffa": 4 pericolose
        analizza(client, url=f"https://truffa{numero}.com" if numero % 3 == 0 else f"https://sito{numero}.it")

    tutte = client.get("/api/history", params={"per_pagina": 5}).json()
    assert (tutte["totale"], tutte["pagine"], len(tutte["voci"])) == (12, 3, 5)
    ultima = client.get("/api/history", params={"per_pagina": 5, "pagina": 3}).json()
    assert len(ultima["voci"]) == 2

    assert client.get("/api/history", params={"verdetto": "Pericoloso"}).json()["totale"] == 4
    futuro = "2099-01-01T00:00:00Z"
    assert client.get("/api/history", params={"dal": futuro}).json()["totale"] == 0
    assert client.get("/api/history", params={"al": futuro}).json()["totale"] == 12


def test_errori_dei_filtri_in_italiano(server):
    client = TestClient(server)
    sbagliato = client.get("/api/history", params={"verdetto": "Forse"})
    assert sbagliato.status_code == 422 and "errore" in sbagliato.json()

    rovesciate = client.get("/api/history", params={"dal": "2026-12-09T00:00:00Z", "al": "2026-12-01T00:00:00Z"})
    assert rovesciate.status_code == 422 and "prima" in rovesciate.json()["errore"]

    assert client.get("/api/history", params={"pagina": 0}).status_code == 422
    assert client.get("/api/history", params={"per_pagina": 500}).status_code == 422


def test_svuota_cronologia(server):                             # RF-15
    client = TestClient(server)
    for numero in range(3):
        analizza(client, url=f"https://sito{numero}.it")
    assert client.delete("/api/history").json() == {"eliminate": 3}
    assert client.get("/api/history").json()["totale"] == 0


def test_riapre_anche_le_analisi_delle_versioni_vecchie(server):   # RF-13
    client = TestClient(server)
    analizza(client, url="https://www.esempio.it")               # crea la sessione e il cookie
    id_sessione = client.cookies.get(main.NOME_COOKIE)
    vecchia = db.salva_analisi(id_sessione, "https://vecchio.it", None, "Sospetto", 50,
                               spiegazione_stato="non_richiesta")   # come quelle della Tappa 3

    dettaglio = client.get(f"/api/analyses/{vecchia['id']}").json()
    assert dettaglio["spiegazione"] is None and dettaglio["segnali"] == []
    assert dettaglio["spiegazione_llm_stato"] == "non_richiesta"


# ---------------------------------------------------------------- Tappa 10a: sicurezza

def test_la_sessione_nasce_solo_con_la_prima_analisi(server):     # RF-18, RNF-16
    client = TestClient(server)
    assert client.get("/api/history").json()["totale"] == 0
    assert client.get("/api/analyses/1").status_code == 404
    assert client.delete("/api/history").json() == {"eliminate": 0}
    assert sessioni_nel_database() == 0 and main.NOME_COOKIE not in client.cookies

    prima = client.post("/api/analyses", json={"url": "https://www.esempio.it"})
    assert main.NOME_COOKIE in prima.headers.get("set-cookie", "")
    assert sessioni_nel_database() == 1

    rinnovo = client.get("/api/history")                            # il cookie si rinnova a ogni visita
    assert main.NOME_COOKIE in rinnovo.headers.get("set-cookie", "")
    analizza(client, url="https://www.altro-esempio.it")
    assert sessioni_nel_database() == 1                              # stessa persona, stessa sessione


def test_intestazioni_di_sicurezza(server):
    client = TestClient(server)
    api = client.get("/api/history")
    assert "default-src 'self'" in api.headers["content-security-policy"]
    assert api.headers["x-content-type-options"] == "nosniff"
    assert api.headers["cache-control"] == "no-store"

    pagina = client.get("/")
    assert pagina.status_code == 200 and "text/html" in pagina.headers["content-type"]
    assert "script-src 'self'" in pagina.headers["content-security-policy"]
    assert pagina.headers["x-frame-options"] == "DENY"

    documentazione = client.get("/docs")                             # RNF-22: Swagger deve funzionare
    assert documentazione.status_code == 200
    assert "content-security-policy" not in documentazione.headers


def test_i_file_del_sito_arrivano_con_il_tipo_giusto(server):
    client = TestClient(server)
    for percorso, tipo in (("/js/comune.js", "text/javascript"), ("/css/style.css", "text/css"),
                           ("/img/logo.svg", "image/svg+xml"), ("/fonts/atkinson-next.woff2", "font/woff2")):
        risposta = client.get(percorso)
        assert risposta.status_code == 200, percorso
        assert risposta.headers["content-type"].startswith(tipo), risposta.headers["content-type"]
        assert risposta.headers["cache-control"] == "no-cache"       # dopo un aggiornamento: niente file vecchi
    uguale = client.get("/css/style.css", headers={"If-None-Match": client.get("/css/style.css").headers["etag"]})
    assert uguale.status_code == 304 and uguale.content == b""         # se il file non è cambiato non si riscarica


def test_la_documentazione_descrive_i_nuovi_errori(server):        # RNF-22
    schema = TestClient(server).get("/openapi.json").json()
    risposte = schema["paths"]["/api/analyses"]["post"]["responses"]
    assert {"411", "413", "422", "429", "503"} <= set(risposte)


def test_troppe_analisi_in_poco_tempo(server, monkeypatch):       # RNF-14
    monkeypatch.setattr(sicurezza, "limite_analisi", sicurezza.LimiteAnalisi(per_sessione=2, per_indirizzo=100))
    anna, bruno = TestClient(server), TestClient(server)
    analizza(anna, url="https://sito1.it")
    analizza(anna, url="https://sito2.it")

    bloccata = anna.post("/api/analyses", json={"url": "https://sito3.it"})
    assert bloccata.status_code == 429
    assert 1 <= int(bloccata.headers["retry-after"]) <= 60
    assert "Aspetta" in bloccata.json()["errore"]
    assert anna.get("/api/history").json()["totale"] == 2           # quella bloccata non è stata salvata

    analizza(bruno, url="https://sito3.it")                          # un'altra persona non è toccata


def test_cancellare_i_cookie_non_aggira_il_limite(server, monkeypatch):   # RNF-14
    monkeypatch.setattr(sicurezza, "limite_analisi", sicurezza.LimiteAnalisi(per_sessione=100, per_indirizzo=3))
    for numero in range(3):
        analizza(TestClient(server), url=f"https://sito{numero}.it")   # ogni volta un "browser" nuovo
    respinta = TestClient(server).post("/api/analyses", json={"url": "https://sito9.it"})
    assert respinta.status_code == 429
    assert sessioni_nel_database() == 3                              # nessuna sessione creata per niente


def test_richiesta_troppo_grande(server):                          # RNF-14
    client = TestClient(server)
    enorme = b'{"testo": "' + b"a" * (70 * 1024) + b'"}'
    risposta = client.post("/api/analyses", content=enorme, headers={"Content-Type": "application/json"})
    assert risposta.status_code == 413
    assert "troppo grande" in risposta.json()["errore"]


def test_caratteri_invisibili(server):                             # RNF-14
    client = TestClient(server)
    rifiutata = client.post("/api/analyses", json={"url": "https://esempio.it/\u0000login"})
    assert rifiutata.status_code == 422 and "caratteri non validi" in rifiutata.json()["errore"]
    pulita = analizza(client, testo="Il tuo conto\u0000 è stato bloccato\u0007 oggi.")
    assert pulita["testo"] == "Il tuo conto è stato bloccato oggi."


def test_errore_imprevisto_senza_dettagli_tecnici(server, monkeypatch):
    def guasto(url, testo):
        raise RuntimeError("dettaglio interno del server")

    monkeypatch.setattr(analisi_combinata, "analizza", guasto)
    client = TestClient(server, raise_server_exceptions=False)
    risposta = client.post("/api/analyses", json={"url": "https://www.esempio.it"})
    assert risposta.status_code == 500
    assert risposta.json() == {"errore": "Si è verificato un errore imprevisto. Riprova tra poco."}
    assert "dettaglio interno" not in risposta.text
    assert "default-src 'self'" in risposta.headers["content-security-policy"]
    assert sessioni_nel_database() == 0                              # niente sessione per un'analisi fallita
