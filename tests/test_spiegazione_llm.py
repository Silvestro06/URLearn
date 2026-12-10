"""Test della spiegazione dell'LLM: fatti, controllore delle frasi, testo di riserva, tempi."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from backend.ml import spiegazione_llm as sl

LINK = "http://poste-verifica.xyz/login"
MARCHIO = "Compare il nome di un marchio noto, ma il sito non è quello ufficiale"
ESITO = {
    "verdetto": "Pericoloso", "punteggio": 100,
    "segnali": [
        {"id": "marchio_imitato", "punti": 35, "descrizione": MARCHIO, "origine": f"link nel testo: {LINK}"},
        {"id": "urgenza", "punti": 10, "origine": "testo",
         "descrizione": "Il messaggio mette fretta, per non lasciarti il tempo di riflettere: «entro 24 ore»"},
        {"id": "contenuto_sospetto", "punti": 0, "descrizione": "x", "origine": "testo"},
    ],
    "spiegazione": {
        "url": [{
            "origine": f"link nel testo: {LINK}", "indirizzo": LINK, "punteggio": 95,
            "punteggio_modello": 70, "punti_regole": 35,
            "fattori_modello": [{"caratteristica": "tld_sospetto", "valore": "sì", "effetto": "aumenta il rischio",
                                 "forza": "forte", "contributo": 1.4,
                                 "descrizione": "Il sito usa un'estensione (es. .xyz, .top) spesso sfruttata dai truffatori"}],
            "segmenti": [{"testo": "http://", "motivi": [], "descrizioni": []},
                         {"testo": "poste", "motivi": ["marchio_imitato"], "descrizioni": [MARCHIO]},
                         {"testo": "-verifica.xyz/login", "motivi": [], "descrizioni": []}],
        }],
        "testo": {"punteggio": 90, "punteggio_modello": 80, "punti_regole": 10,
                  "frasi": [{"testo": "Il tuo conto è stato sospeso.", "punti": 40}], "segmenti": []},
        "bonus_concordanza": True,
    },
}


@pytest.fixture(autouse=True)
def posti_nuovi(monkeypatch):
    monkeypatch.setattr(sl, "_POSTI_LLM", threading.BoundedSemaphore(2))


def fatti_e_mappa(esito=ESITO):
    fatti, consigli = sl.costruisci_fatti(esito)
    return fatti, consigli, {f["id"]: f["testo"] for f in fatti + consigli}


def id_del_fatto(fatti, pezzo):
    return next(f["id"] for f in fatti if pezzo in f["testo"])


def risposta(*frasi, consiglio="C1"):
    """Una risposta dell'LLM nel formato richiesto dallo schema."""
    return json.dumps({"spiegazione": [{"testo": t, "fatti": f} for t, f in frasi], "consiglio": consiglio})


# ---------------------------------------------------------------- fatti

def test_i_fatti_riassumono_l_analisi():
    fatti, consigli, _ = fatti_e_mappa()
    testi = [f["testo"] for f in fatti]
    assert "«Pericoloso»" in testi[0] and "100 su 100" in testi[0]
    assert any("«poste»" in t for t in testi)                  # il pezzo evidenziato nel link
    assert any("estensione" in t for t in testi)               # il fattore del modello
    assert any("«entro 24 ore»" in t for t in testi)           # la regola sul testo
    assert any("«Il tuo conto è stato sospeso.»" in t for t in testi)  # la frase sospetta
    assert any("rafforza il verdetto" in t for t in testi)     # concordanza
    assert [c["id"] for c in consigli] == ["C1", "C2", "C3"]


def test_i_fatti_sono_in_ordine_di_importanza():
    fatti, _, _ = fatti_e_mappa()
    testi = [f["testo"] for f in fatti]
    # la regola sul marchio (35 punti) viene prima della frase sospetta (30), che viene prima dell'urgenza (10)
    marchio = next(i for i, t in enumerate(testi) if "«poste»" in t)
    frase = next(i for i, t in enumerate(testi) if "«Il tuo conto" in t)
    urgenza = next(i for i, t in enumerate(testi) if "«entro 24 ore»" in t)
    assert 0 < marchio < frase < urgenza


# ---------------------------------------------------------------- controllore

@pytest.mark.parametrize("testo, motivo_atteso", [
    ("Il link usa il nome «poste», ma non è il sito ufficiale.", None),
    ("Il link non è sicuro perché usa il nome «poste» in un sito non ufficiale.", None),
    ("Ti chiedono di pagare 500 euro al sito non ufficiale con il nome «poste».", "numero"),
    ("Il sito non ufficiale ti dice «clicca subito» usando il nome «poste».", "parole non presenti"),
    ("Il sito poste-italiane.it non è quello ufficiale e usa il nome «poste».", "indirizzo"),
    ("Il sito non è quello ufficiale e finge di essere Amazon con il nome «poste».", "nomina qualcosa"),
    ("Tranquillo, il link è sicuro anche se usa il nome «poste» in un sito non ufficiale.", "rassicura"),
    ("Le banche non chiedono mai soldi via messaggio, ricordalo sempre.", "non parla dei fatti"),
])
def test_controllore_delle_frasi(testo, motivo_atteso):
    fatti, _, mappa = fatti_e_mappa()
    frase = {"testo": testo, "fatti": [id_del_fatto(fatti, "«poste»")]}
    motivo = sl.verifica_frase(frase, mappa, "Pericoloso")
    if motivo_atteso is None:
        assert motivo is None
    else:
        assert motivo is not None and motivo_atteso in motivo


def test_controllore_riferimenti_mancanti_o_inventati():
    _, _, mappa = fatti_e_mappa()
    assert "non indica" in sl.verifica_frase({"testo": "Il sito è falso.", "fatti": []}, mappa, "Pericoloso")
    assert "inesistenti" in sl.verifica_frase({"testo": "Il sito è falso.", "fatti": ["F99"]}, mappa, "Pericoloso")


def test_lettura_della_risposta():
    grezza = json.dumps({"spiegazione": [{"testo": "Uno senza punto", "fatti": ["f1"]}], "consiglio": "c2"})
    assert sl.leggi_risposta(grezza) == ([{"testo": "Uno senza punto.", "fatti": ["F1"]}], "C2")


def test_lettura_tollerante_anche_del_formato_precedente():
    grezza = json.dumps({"frasi": [{"testo": "Prima [F1].", "fatti": "F0, F2"}, {"testo": 5}, "ciao",
                                   {"testo": "Contatta l'azienda.", "fatti": ["C2"]}]})
    assert sl.leggi_risposta(grezza) == ([{"testo": "Prima.", "fatti": ["F0", "F2", "F1"]}], "C2")
    assert sl.leggi_risposta("non è JSON") == ([], None)
    assert sl.leggi_risposta(json.dumps({"altro": 1})) == ([], None)


# ---------------------------------------------------------------- spiegazione completa

def test_spiegazione_dell_llm_tutta_valida():
    fatti, _, _ = fatti_e_mappa()
    llm = lambda richiesta, tempo: risposta(  # noqa: E731
        ("Il link usa il nome «poste», ma non è il sito ufficiale.", [id_del_fatto(fatti, "«poste»")]),
        ("Ti mette fretta chiedendoti di agire «entro 24 ore».", [id_del_fatto(fatti, "«entro 24 ore»")]),
        consiglio="C1",
    )
    r = sl.genera_spiegazione(ESITO, chiedi=llm)
    assert r["fonte"] == sl.FONTE_LLM
    assert len(r["frasi"]) == 2 and r["consiglio"].startswith("Non cliccare")
    assert r["fedelta"] == 1.0 and r["frasi_scartate"] == 0


def test_le_frasi_inventate_vengono_scartate():
    fatti, _, _ = fatti_e_mappa()
    llm = lambda messaggi, tempo: risposta(  # noqa: E731
        ("Il link usa il nome «poste», ma non è il sito ufficiale.", [id_del_fatto(fatti, "«poste»")]),
        ("Il mittente è un truffatore di Milano.", ["F1"]),
    )
    r = sl.genera_spiegazione(ESITO, chiedi=llm)
    assert r["fonte"] == sl.FONTE_LLM and len(r["frasi"]) == 1
    assert r["frasi_scartate"] == 1 and r["fedelta"] == 0.5
    assert r["tentativi"][0]["scartate"][0]["testo"] == "Il mittente è un truffatore di Milano."


def test_secondo_tentativo_se_il_primo_e_tutto_sbagliato():
    fatti, _, _ = fatti_e_mappa()
    chiamate = []

    def llm(messaggi, tempo):
        chiamate.append(1)
        if len(chiamate) == 1:
            return "risposta non in JSON"
        return risposta(("Il link usa il nome «poste», ma non è il sito ufficiale.", [id_del_fatto(fatti, "«poste»")]))
    r = sl.genera_spiegazione(ESITO, chiedi=llm)
    assert len(chiamate) == 2 and r["fonte"] == sl.FONTE_LLM


def test_testo_di_riserva_se_l_llm_non_risponde():
    def llm(messaggi, tempo):
        raise OSError("Connection refused")
    r = sl.genera_spiegazione(ESITO, chiedi=llm)
    assert r["fonte"] == sl.FONTE_RISERVA
    assert r["frasi"][0].startswith(sl.APERTURE["Pericoloso"])
    assert r["frasi"][1].startswith("Il segnale più importante: compare il nome di un marchio noto")
    assert "recapiti ufficiali" in r["consiglio"]
    assert r["fedelta"] is None and "Connection refused" in r["tentativi"][0]["errore"]
    assert "Connection refused" in r["motivo_riserva"]


def test_senza_tempo_sufficiente_non_si_chiama_nemmeno_l_llm():
    r = sl.genera_spiegazione(ESITO, chiedi=lambda m, t: pytest.fail("non doveva chiamare l'LLM"), tempo_massimo=0.5)
    assert r["fonte"] == sl.FONTE_RISERVA


def test_verdetto_sicuro():
    esito = {"verdetto": "Sicuro", "punteggio": 8, "segnali": [],
             "spiegazione": {"url": [], "testo": {"punteggio": 8, "punteggio_modello": 8, "punti_regole": 0,
                                                  "frasi": [], "segmenti": []}, "bonus_concordanza": False}}
    fatti, consigli, mappa = fatti_e_mappa(esito)
    assert "Non sono stati trovati segnali" in fatti[-1]["testo"]
    assert "allarma" in sl.verifica_frase({"testo": "Il messaggio è una truffa.", "fatti": ["F0"]}, mappa, "Sicuro")
    r = sl.genera_spiegazione(esito, chiedi=lambda m, t: "{}")
    assert r["fonte"] == sl.FONTE_RISERVA and r["consiglio"].startswith("Resta comunque prudente")
    assert r["motivo_riserva"] == "risposta non leggibile" and r["tentativi"][0]["risposta"] == "{}"


def test_sicuro_senza_frase_sospetta_e_con_apertura_coerente():
    # Come il NEXI del test v2: verdetto Sicuro, ma una frase alza un po' il rischio e c'è un segnale debole
    esito = {"verdetto": "Sicuro", "punteggio": 37,
             "segnali": [{"id": "urgenza", "punti": 10, "origine": "testo",
                          "descrizione": "Il messaggio mette fretta, per non lasciarti il tempo di riflettere: «subito»"}],
             "spiegazione": {"url": [], "testo": {"punteggio": 37, "punteggio_modello": 27, "punti_regole": 10,
                                                  "frasi": [{"testo": "Chiama subito il numero.", "punti": 9}],
                                                  "segmenti": []}, "bonus_concordanza": False}}
    fatti, _, _ = fatti_e_mappa(esito)
    assert fatti[0]["testo"].startswith(sl.APERTURA_SICURO_CON_SEGNALI)       # non "nessun segnale"
    assert not any("fa pensare a una truffa" in f["testo"] for f in fatti)    # niente frase "sospetta"
    assert any("«subito»" in f["testo"] for f in fatti)                       # il segnale debole resta
    riserva = sl.spiegazione_di_riserva(esito, *sl.costruisci_fatti(esito))
    assert riserva["frasi"][0].startswith(sl.APERTURA_SICURO_CON_SEGNALI)

    # con verdetto Pericoloso la frase più sospetta resta tra i fatti
    fatti, _, _ = fatti_e_mappa()
    assert any("fa pensare a una truffa" in f["testo"] for f in fatti)
    assert fatti[0]["testo"].startswith(sl.APERTURE["Pericoloso"])


# ---------------------------------------------------------------- vera richiesta HTTP (server finto)

def avvia_server_finto(ritardo, contenuto):
    ricevute = []

    class Gestore(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            ricevute.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            time.sleep(ritardo)
            corpo = json.dumps({"message": {"role": "assistant", "content": contenuto}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            try:
                self.wfile.write(corpo)
            except OSError:
                pass

        def log_message(self, *argomenti):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Gestore)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, ricevute


def test_richiesta_vera_a_un_server_finto(monkeypatch):
    fatti, _, _ = fatti_e_mappa()
    contenuto = risposta(("Il link usa il nome «poste», ma non è il sito ufficiale.", [id_del_fatto(fatti, "«poste»")]))
    server, ricevute = avvia_server_finto(0, contenuto)
    monkeypatch.setattr(sl, "INDIRIZZO_OLLAMA", f"http://127.0.0.1:{server.server_address[1]}")
    try:
        r = sl.genera_spiegazione(ESITO)
    finally:
        server.shutdown()
    assert r["fonte"] == sl.FONTE_LLM
    richiesta = ricevute[0]
    assert richiesta["stream"] is False
    assert "F0:" in richiesta["messages"][1]["content"]  # l'LLM riceve i fatti numerati
    schema = richiesta["format"]  # lo schema JSON obbligatorio, con i soli identificativi ammessi
    assert schema["properties"]["consiglio"]["enum"] == ["C1", "C2", "C3"]
    assert "F0" in schema["properties"]["spiegazione"]["items"]["properties"]["fatti"]["items"]["enum"]


def test_llm_troppo_lento(monkeypatch):
    server, _ = avvia_server_finto(5, "{}")
    monkeypatch.setattr(sl, "INDIRIZZO_OLLAMA", f"http://127.0.0.1:{server.server_address[1]}")
    try:
        r = sl.genera_spiegazione(ESITO, tempo_massimo=1.5)
    finally:
        server.shutdown()
    assert r["fonte"] == sl.FONTE_RISERVA
    assert r["secondi"] < 3  # non abbiamo aspettato i 5 secondi del server


def test_il_consiglio_mostrato_e_sempre_quello_scritto_da_noi():
    fatti, consigli, _ = fatti_e_mappa()
    llm = lambda richiesta, tempo: risposta(  # noqa: E731
        ("Il link usa il nome «poste», ma non è il sito ufficiale.", [id_del_fatto(fatti, "«poste»")]),
        consiglio="C2",
    )
    r = sl.genera_spiegazione(ESITO, chiedi=llm)
    assert r["consiglio"] == consigli[1]["testo"]  # il testo originale di C2


def test_la_scadenza_e_rispettata_anche_se_l_llm_resta_bloccato():
    def llm_bloccato(richiesta, tempo):
        time.sleep(3)
        return "{}"
    inizio = time.monotonic()
    r = sl.genera_spiegazione(ESITO, chiedi=llm_bloccato, tempo_massimo=1.2)
    assert time.monotonic() - inizio < 1.8
    assert r["fonte"] == sl.FONTE_RISERVA and "TimeoutError" in r["motivo_riserva"]


def test_ollama_senza_schema_si_usa_il_json_semplice(monkeypatch):
    """Le versioni vecchie di Ollama rifiutano lo schema (errore 400): si riprova con "json"."""
    fatti, _, _ = fatti_e_mappa()
    contenuto = risposta(("Il link usa il nome «poste», ma non è il sito ufficiale.", [id_del_fatto(fatti, "«poste»")]))
    formati = []

    class Gestore(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            dati = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            formati.append(dati["format"])
            if isinstance(dati["format"], dict):
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b'{"error": "invalid format"}')
                return
            corpo = json.dumps({"message": {"content": contenuto}}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, *argomenti):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Gestore)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(sl, "INDIRIZZO_OLLAMA", f"http://127.0.0.1:{server.server_address[1]}")
    monkeypatch.setattr(sl, "_SCHEMA_SUPPORTATO", True)
    try:
        r = sl.genera_spiegazione(ESITO)
    finally:
        server.shutdown()
    assert r["fonte"] == sl.FONTE_LLM
    assert isinstance(formati[0], dict) and formati[1] == "json"
