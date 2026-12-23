"""Test dello strumento per la prova di carico (Tappa 10b).

I conti (percentile, riassunto, requisiti) si provano con numeri inventati. Lo strumento intero si
prova contro un piccolo server FINTO, acceso qui sul momento, che imita le API di URLearn: così il
test dura pochi secondi e non servono modelli né Ollama.
"""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from strumenti import prova_di_carico as carico


# ---------------------------------------------------------------- I conti

def test_percentile():
    tempi = list(range(1, 21))                  # 20 tempi: 1, 2, ..., 20
    assert carico.percentile(tempi, 95) == 19   # il 95% di 20 è 19: il 19° della fila
    assert carico.percentile(tempi, 50) == 10
    assert carico.percentile([7], 95) == 7
    assert carico.percentile([3, 1, 2], 100) == 3   # l'ordine iniziale non conta
    assert carico.percentile([], 95) is None


def misura(verdetto=0.5, spiegazione=4.0, fonte="assistente IA", errore=None):
    m = {"verdetto_secondi": verdetto, "spiegazione_secondi": spiegazione, "spiegazione": fonte}
    if errore:
        m["errore"] = errore
    return m


def test_riassunto():
    misure = [misura(0.4), misura(0.6, 9.0, "testo automatico"), misura(0.5, None, "non arrivata"),
              misura(2.0, errore="analisi: codice 429")]
    r = carico.riassumi(misure)
    assert (r["analisi"], r["errori"]) == (4, 1)
    assert r["primo_errore"] == "analisi: codice 429"
    assert r["verdetto_mediana"] == 0.5 and r["verdetto_massimo"] == 0.6   # quelle con errore non contano
    assert r["spiegazione_massimo"] == 9.0
    assert (r["spiegazioni_assistente"], r["spiegazioni_automatiche"], r["spiegazioni_non_arrivate"]) == (1, 1, 1)


def test_requisiti_superati():
    r = carico.riassumi([misura(0.3 + i / 100, 5.0) for i in range(40)])
    assert all(esito["superato"] for esito in carico.controlla_requisiti(r, 10))


def test_requisiti_non_superati():
    lenti = carico.riassumi([misura(4.0, 5.0)] * 20)                            # verdetto troppo lento
    assert [e["superato"] for e in carico.controlla_requisiti(lenti, 10)] == [False, True, False]

    spiegazione_lenta = carico.riassumi([misura(0.5, 11.0)] * 20)              # spiegazione oltre 10 s
    assert [e["superato"] for e in carico.controlla_requisiti(spiegazione_lenta, 10)] == [True, False, False]

    con_errori = carico.riassumi([misura()] * 19 + [misura(errore="analisi: il server non ha risposto")])
    assert [e["superato"] for e in carico.controlla_requisiti(con_errori, 10)] == [True, True, False]

    vuota = carico.riassumi([])
    assert not any(e["superato"] for e in carico.controlla_requisiti(vuota, 10))


def test_le_opzioni_sbagliate_vengono_rifiutate():
    with pytest.raises(SystemExit):
        carico.leggi_argomenti(["--utenti", "0"])
    with pytest.raises(SystemExit):
        carico.leggi_argomenti(["--pausa", "20", "10"])


# ---------------------------------------------------------------- Lo strumento intero, con un server finto

class ServerFinto(BaseHTTPRequestHandler):
    """Imita le API di URLearn: verdetto subito, spiegazione pronta alla seconda richiesta."""
    stato = None   # dati condivisi tra le richieste, preparati dal test

    def log_message(self, *args):       # niente scritte nel terminale per ogni richiesta
        pass

    def _rispondi(self, codice, dati=None, cookie=None):
        corpo = json.dumps(dati).encode() if dati is not None else b""
        self.send_response(codice)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        if cookie:
            self.send_header("Set-Cookie", f"urlearn_sessione={cookie}; Path=/; HttpOnly")
        self.end_headers()
        self.wfile.write(corpo)

    def _sessione(self):
        trovato = re.search(r"urlearn_sessione=([\w-]+)", self.headers.get("Cookie", ""))
        return trovato.group(1) if trovato else None

    def do_GET(self):
        s = self.stato
        if self.path == "/api/health":
            return self._rispondi(200, {"stato": "ok"})
        if self.path == "/openapi.json":
            return self._rispondi(200, {"info": {"version": "finta"}})
        if self.path.startswith("/api/history"):
            return self._rispondi(200, {"voci": [], "totale": 0})
        trovato = re.fullmatch(r"/api/analyses/(\d+)/spiegazione", self.path)
        if trovato:
            with s["lucchetto"]:
                numero = int(trovato.group(1))
                s["richieste_spiegazione"][numero] = s["richieste_spiegazione"].get(numero, 0) + 1
                pronta = s["richieste_spiegazione"][numero] >= 2
            if pronta:
                return self._rispondi(200, {"stato": "pronta", "fonte": "assistente IA", "frasi": ["ok"]})
            return self._rispondi(200, {"stato": "in_preparazione"})
        return self._rispondi(404, {"errore": "Analisi non trovata."})

    def do_POST(self):
        s = self.stato
        dati = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert dati["forza_nuova"] is True and ("url" in dati or "testo" in dati)
        with s["lucchetto"]:
            if s["rispondi_429"]:
                return self._rispondi(429, {"errore": "Hai chiesto molte analisi in poco tempo."})
            sessione = self._sessione()
            nuova = sessione is None
            if nuova:
                sessione = f"sessione-{len(s['sessioni']) + 1}"
                s["sessioni"][sessione] = 0
            s["sessioni"][sessione] += 1
            s["prossimo_id"] += 1
            numero = s["prossimo_id"]
        self._rispondi(200, {"id": numero, "verdetto": "Sicuro", "punteggio": 10},
                       cookie=sessione if nuova else None)

    def do_DELETE(self):
        s = self.stato
        with s["lucchetto"]:
            s["svuotate"].append(self._sessione())
        self._rispondi(200, {"eliminate": 1})


@pytest.fixture
def server_finto():
    ServerFinto.stato = {"lucchetto": threading.Lock(), "sessioni": {}, "prossimo_id": 0,
                         "richieste_spiegazione": {}, "svuotate": [], "rispondi_429": False}
    server = ThreadingHTTPServer(("127.0.0.1", 0), ServerFinto)   # porta 0 = una porta libera qualsiasi
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", ServerFinto.stato
    server.shutdown()
    server.server_close()


def opzioni_veloci(indirizzo, cartella, utenti=3):
    return ["--indirizzo", indirizzo, "--utenti", str(utenti), "--durata", "1.5", "--riferimento", "2",
            "--pausa", "0.01", "0.03", "--intervallo", "0.02", "--cartella", str(cartella)]


def test_prova_completa_con_server_finto(server_finto, tmp_path, capsys):
    indirizzo, stato = server_finto
    assert carico.main(opzioni_veloci(indirizzo, tmp_path)) == 0     # 0 = tutti i requisiti superati

    uscita = capsys.readouterr().out
    assert "RNF-01  SUPERATO" in uscita and "RNF-03  SUPERATO" in uscita
    assert "versione finta" in uscita

    # 1 persona di riferimento + 3 persone simulate = 4 sessioni, cioè 4 "browser" diversi,
    # e ognuno, alla fine, ha svuotato la sua cronologia
    assert len(stato["sessioni"]) == 4
    assert sorted(stato["svuotate"]) == sorted(stato["sessioni"])

    salvati = list(tmp_path.glob("prova_*.json"))
    assert len(salvati) == 1
    risultati = json.loads(salvati[0].read_text(encoding="utf-8"))
    assert risultati["riferimento"]["riassunto"]["analisi"] == 2
    assert risultati["carico"]["riassunto"]["analisi"] >= 3          # almeno un giro per persona
    assert risultati["carico"]["riassunto"]["errori"] == 0
    assert {m["persona"] for m in risultati["carico"]["misure"]} == {1, 2, 3}


def test_gli_errori_del_server_vengono_contati(server_finto, tmp_path, capsys):
    indirizzo, stato = server_finto
    stato["rispondi_429"] = True
    assert carico.main(opzioni_veloci(indirizzo, tmp_path)) == 2     # si ferma già con una persona
    assert "codice 429" in capsys.readouterr().out

    assert carico.main(opzioni_veloci(indirizzo, tmp_path) + ["--riferimento", "0"]) == 1
    risultati = json.loads(next(tmp_path.glob("prova_*.json")).read_text(encoding="utf-8"))
    assert risultati["carico"]["riassunto"]["errori"] == risultati["carico"]["riassunto"]["analisi"] > 0
    assert not risultati["requisiti"][2]["superato"]                 # RNF-03 non superato


def test_versione_tls_solo_con_https():
    assert carico.versione_tls("http://127.0.0.1:8000") is None


def test_il_certificato_indicato_deve_esistere(tmp_path):
    with pytest.raises(SystemExit):
        carico.leggi_argomenti(["--certificato", str(tmp_path / "non-esiste.crt")])


def test_server_spento(tmp_path, capsys):
    assert carico.main(["--indirizzo", "http://127.0.0.1:9", "--cartella", str(tmp_path)]) == 2
    assert "Il server non risponde" in capsys.readouterr().out
