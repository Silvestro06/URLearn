"""Test delle protezioni del server (Tappa 10a): RNF-13 e RNF-14.

Questi test non hanno bisogno di FastAPI: provano le protezioni una per una. I test con il server
vero (le stesse protezioni viste "da fuori", con richieste HTTP) sono in test_api.py.
"""
import asyncio
import re
import socket
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend import sicurezza
from backend.schemas import RichiestaAnalisi


# ---------------------------------------------------------------- Intestazioni HTTP

def test_ogni_pagina_ha_la_politica_dei_contenuti():
    for percorso in ("/", "/index.html", "/analizza.html", "/cronologia.html", "/api/history", "/api/analyses/3"):
        intestazioni = sicurezza.intestazioni_sicurezza(percorso)
        assert "default-src 'self'" in intestazioni["Content-Security-Policy"]
        assert intestazioni["X-Content-Type-Options"] == "nosniff"
        assert intestazioni["X-Frame-Options"] == "DENY"
        assert intestazioni["Referrer-Policy"] == "no-referrer"


def test_la_documentazione_delle_api_resta_leggibile():          # RNF-22
    for percorso in ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"):
        assert "Content-Security-Policy" not in sicurezza.intestazioni_sicurezza(percorso)


def test_le_risposte_delle_api_non_finiscono_nella_cache():      # la cronologia è personale
    assert sicurezza.intestazioni_sicurezza("/api/history")["Cache-Control"] == "no-store"


def test_dopo_un_aggiornamento_il_browser_non_usa_i_file_vecchi():
    for percorso in ("/", "/analizza.html", "/css/style.css", "/js/comune.js", "/data/impara.json"):
        assert sicurezza.intestazioni_sicurezza(percorso)["Cache-Control"] == "no-cache"   # "chiedi se è cambiato"


def test_le_pagine_non_hanno_script_o_stili_scritti_dentro_l_html():
    """La CSP blocca gli script e gli stili scritti dentro le pagine: controlliamo che non ce ne siano."""
    cartella = Path(__file__).parent.parent / "frontend"
    for pagina in cartella.glob("*.html"):
        html = pagina.read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), f"script dentro {pagina.name}"
        assert "<style" not in html and " style=" not in html, f"stile dentro {pagina.name}"
        assert re.search(r"\son[a-z]+\s*=", html) is None, f"gestore di eventi dentro {pagina.name}"


# ---------------------------------------------------------------- Middleware (filtro delle richieste)

def chiama(applicazione, percorso="/", intestazioni=()):
    """Simula una richiesta HTTP come la farebbe il server, e raccoglie la risposta."""
    inviati = []

    async def ricevi():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def invia(messaggio):
        inviati.append(messaggio)

    scope = {"type": "http", "path": percorso, "headers": list(intestazioni)}
    asyncio.run(applicazione(scope, ricevi, invia))
    inizio = inviati[0]
    return inizio["status"], dict(inizio["headers"]), b"".join(m.get("body", b"") for m in inviati[1:])


async def app_di_prova(scope, receive, send):
    await send({"type": "http.response.start", "status": 200,
                "headers": [(b"content-type", b"text/plain"), (b"x-frame-options", b"SAMEORIGIN")]})
    await send({"type": "http.response.body", "body": b"ciao"})


def test_il_middleware_aggiunge_le_intestazioni_senza_cambiare_la_risposta():
    stato, intestazioni, corpo = chiama(sicurezza.MiddlewareSicurezza(app_di_prova), "/api/history")
    assert (stato, corpo) == (200, b"ciao")
    assert b"default-src 'self'" in intestazioni[b"content-security-policy"]
    assert intestazioni[b"cache-control"] == b"no-store"
    assert intestazioni[b"x-frame-options"] == b"SAMEORIGIN"   # se la risposta ce l'ha già, non la tocchiamo


def test_le_richieste_troppo_grandi_vengono_respinte_subito():   # RNF-14
    chiamata = []

    async def non_deve_arrivare(scope, receive, send):
        chiamata.append(True)

    grande = [(b"content-length", str(sicurezza.CORPO_MASSIMO + 1).encode())]
    stato, intestazioni, corpo = chiama(sicurezza.MiddlewareSicurezza(non_deve_arrivare), "/api/analyses", grande)
    assert stato == 413 and not chiamata
    assert "troppo grande" in corpo.decode("utf-8")
    assert b"content-security-policy" in intestazioni

    giusta = [(b"content-length", str(sicurezza.CORPO_MASSIMO).encode())]
    assert chiama(sicurezza.MiddlewareSicurezza(app_di_prova), "/api/analyses", giusta)[0] == 200


def test_le_richieste_senza_lunghezza_dichiarata_vengono_respinte():
    """L'invio "a pezzi" (chunked) permetterebbe di non dichiarare la lunghezza: lo rifiutiamo."""
    a_pezzi = [(b"transfer-encoding", b"chunked")]
    stato, _, corpo = chiama(sicurezza.MiddlewareSicurezza(app_di_prova), "/api/analyses", a_pezzi)
    assert stato == 411 and "lunghezza" in corpo.decode("utf-8")
    sbagliata = [(b"content-length", b"tantissimo")]
    assert chiama(sicurezza.MiddlewareSicurezza(app_di_prova), "/api/analyses", sbagliata)[0] == 400


def test_il_middleware_lascia_passare_i_messaggi_che_non_sono_richieste_http():
    ricevuti = []

    async def applicazione(scope, receive, send):
        ricevuti.append(scope["type"])

    asyncio.run(sicurezza.MiddlewareSicurezza(applicazione)({"type": "lifespan"}, None, None))
    assert ricevuti == ["lifespan"]


# ---------------------------------------------------------------- Limite alle analisi (RNF-14)

class OrologioFinto:
    """Un orologio che va avanti solo quando lo diciamo noi: i test non devono aspettare un minuto vero."""

    def __init__(self):
        self.adesso = 1000.0

    def __call__(self):
        return self.adesso


def test_oltre_il_limite_bisogna_aspettare():
    orologio = OrologioFinto()
    limite = sicurezza.LimiteAnalisi(per_sessione=3, per_indirizzo=100, orologio=orologio)
    for _ in range(3):
        assert limite.prova("anna", "10.0.0.1") == 0
        orologio.adesso += 5                 # un'analisi ogni 5 secondi
    assert limite.prova("anna", "10.0.0.1") == 45   # la prima scade 60 s dopo essere stata fatta

    orologio.adesso += 44
    assert limite.prova("anna", "10.0.0.1") == 1    # manca ancora un secondo
    orologio.adesso += 1
    assert limite.prova("anna", "10.0.0.1") == 0    # la prima analisi è uscita dalla finestra


def test_il_limite_vale_per_ogni_persona_separatamente():
    limite = sicurezza.LimiteAnalisi(per_sessione=2, per_indirizzo=100, orologio=OrologioFinto())
    assert limite.prova("anna", "10.0.0.1") == 0
    assert limite.prova("anna", "10.0.0.1") == 0
    assert limite.prova("anna", "10.0.0.1") > 0
    assert limite.prova("bruno", "10.0.0.1") == 0   # stessa rete, persona diversa: può analizzare


def test_cancellare_i_cookie_non_aggira_il_limite():
    limite = sicurezza.LimiteAnalisi(per_sessione=100, per_indirizzo=3, orologio=OrologioFinto())
    for numero in range(3):
        assert limite.prova(f"sessione-nuova-{numero}", "10.0.0.9") == 0
    assert limite.prova("sessione-nuova-3", "10.0.0.9") > 0   # il limite per indirizzo IP lo ferma
    assert limite.prova("sessione-nuova-4", "10.0.0.10") == 0  # un altro indirizzo non è toccato


def test_chi_non_ha_ancora_una_sessione_conta_solo_per_indirizzo():
    limite = sicurezza.LimiteAnalisi(per_sessione=1, per_indirizzo=3, orologio=OrologioFinto())
    for _ in range(3):
        assert limite.prova(None, "10.0.0.1") == 0   # visitatori nuovi: il limite personale non si applica
    assert limite.prova(None, "10.0.0.1") > 0        # ma quello per indirizzo sì


def test_la_prima_analisi_conta_anche_per_la_sessione_appena_nata():
    limite = sicurezza.LimiteAnalisi(per_sessione=2, per_indirizzo=100, orologio=OrologioFinto())
    assert limite.prova(None, "10.0.0.1") == 0       # prima analisi: la sessione non esiste ancora
    limite.conta_nuova_sessione("anna")              # ... il server la crea e la registra
    assert limite.prova("anna", "10.0.0.1") == 0     # seconda analisi
    assert limite.prova("anna", "10.0.0.1") > 0      # la terza supera il limite di 2


def test_le_richieste_respinte_non_contano():
    orologio = OrologioFinto()
    limite = sicurezza.LimiteAnalisi(per_sessione=1, per_indirizzo=100, orologio=orologio)
    assert limite.prova("anna", "10.0.0.1") == 0
    for _ in range(5):
        assert limite.prova("anna", "10.0.0.1") > 0   # insiste: viene respinta, ma non peggiora l'attesa
    orologio.adesso += 60
    assert limite.prova("anna", "10.0.0.1") == 0


def test_la_memoria_del_limite_non_cresce_all_infinito():
    orologio = OrologioFinto()
    limite = sicurezza.LimiteAnalisi(per_sessione=5, per_indirizzo=10_000_000, orologio=orologio)
    for numero in range(6000):
        limite.prova(f"sessione-{numero}", "10.0.0.1")
    orologio.adesso += 61
    limite.prova("ultima", "10.0.0.1")
    assert len(limite._sessioni) <= 2      # le sessioni ferme da più di un minuto sono state dimenticate


def test_messaggio_di_attesa_in_italiano():
    assert sicurezza.messaggio_attesa(1) == "Hai chiesto molte analisi in poco tempo. Aspetta 1 secondo e riprova."
    assert "Aspetta 30 secondi" in sicurezza.messaggio_attesa(30)


# ---------------------------------------------------------------- Pulizia dell'input (RNF-14)

def test_i_caratteri_invisibili_vengono_tolti_dal_testo():
    richiesta = RichiestaAnalisi(testo="Il tuo conto\x00 è bloccato.\nAccedi\x07 subito\x1b!")
    assert richiesta.testo == "Il tuo conto è bloccato.\nAccedi subito!"   # l'a capo resta


def test_un_testo_fatto_solo_di_caratteri_invisibili_conta_come_vuoto():
    with pytest.raises(ValidationError, match="Inserisci un indirizzo web"):
        RichiestaAnalisi(testo="\x00\x01\x02   ")


def test_un_indirizzo_con_caratteri_invisibili_viene_rifiutato():
    for indirizzo in ("https://esempio.it/\x00login", "https://esem\npio.it", "https://esempio.it/\x7f"):
        with pytest.raises(ValidationError, match="caratteri non validi"):
            RichiestaAnalisi(url=indirizzo)


def test_il_codice_html_nel_testo_viene_conservato_come_semplice_testo():
    """Il server non esegue e non modifica l'HTML: lo tratta come testo. È la pagina a mostrarlo
    sempre come testo (textContent, mai innerHTML), quindi non può diventare uno script."""
    richiesta = RichiestaAnalisi(testo='Clicca qui <script>alert("ciao")</script> subito')
    assert "<script>" in richiesta.testo


def test_le_pagine_non_inseriscono_mai_html_preso_dai_dati():
    cartella = Path(__file__).parent.parent / "frontend" / "js"
    for file in cartella.glob("*.js"):
        codice = file.read_text(encoding="utf-8")
        for pericoloso in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            assert pericoloso not in codice, f"{pericoloso} in {file.name}"


# ---------------------------------------------------------------- Analisi passiva (RNF-13)

MODULI_DI_ANALISI = Path(__file__).parent.parent / "backend" / "ml"
STRUMENTI_DI_RETE = re.compile(
    r"^\s*(import|from)\s+(socket|requests|httpx|aiohttp|http\.client|urllib\.request|urllib3)\b", re.MULTILINE)


def test_i_moduli_di_analisi_non_possono_collegarsi_a_internet():
    """Il server non visita mai gli indirizzi analizzati: l'analisi guarda solo come sono scritti.
    L'unico modulo che usa la rete è quello dell'assistente IA, e solo verso Ollama."""
    for modulo in MODULI_DI_ANALISI.glob("*.py"):
        sorgente = modulo.read_text(encoding="utf-8")
        if modulo.name == "spiegazione_llm.py":
            continue
        assert not STRUMENTI_DI_RETE.search(sorgente), f"{modulo.name} importa uno strumento di rete"
        assert "urlopen" not in sorgente, modulo.name


def test_l_assistente_si_collega_solo_all_indirizzo_di_ollama():
    sorgente = (MODULI_DI_ANALISI / "spiegazione_llm.py").read_text(encoding="utf-8")
    richieste = re.findall(r"urllib\.request\.Request\(([^,]+),", sorgente)
    assert richieste == ['f"{INDIRIZZO_OLLAMA}/api/chat"']


def test_analizzare_un_indirizzo_non_apre_connessioni(monkeypatch):
    """Durante mascheramento, caratteristiche, regole ed evidenziazioni ogni connessione è vietata:
    se il codice provasse a visitare l'indirizzo (o anche solo a cercarne il server), il test fallirebbe."""
    from backend.ml.analisi_combinata import maschera_input
    from backend.ml.caratteristiche_url import caratteristiche_dominio, estrai_caratteristiche
    from backend.ml.evidenzia_url import evidenziazioni_url
    from backend.ml.regole_url import segnali_resto_url

    def vietato(*args, **kwargs):
        raise AssertionError("tentativo di connessione durante l'analisi")

    monkeypatch.setattr(socket.socket, "connect", vietato)
    monkeypatch.setattr(socket, "create_connection", vietato)
    monkeypatch.setattr(socket, "getaddrinfo", vietato)

    indirizzo, testo, _ = maschera_input("http://paypa1-login.sicurezza-conto.xyz/verifica?account=1",
                                         "Scrivi a mario.rossi@esempio.it entro oggi")
    assert "mario.rossi" not in testo
    assert estrai_caratteristiche(indirizzo)
    caratteristiche_dominio(indirizzo)
    segnali = segnali_resto_url(indirizzo)
    evidenziazioni_url(indirizzo, segnali, [])
