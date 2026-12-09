"""Test della pulizia del testo e dell'analisi combinata (con analizzatori 'finti')."""
from backend.ml import analisi_combinata
from backend.ml.preparazione_testo import pulisci_testo
from backend.ml.punteggio import combina_punteggi


def test_pulizia_del_testo():
    testo = "Scrivi a mario.rossi@enron.com   oppure vai su https://sito.it/a\n\nGrazie"
    assert pulisci_testo(testo) == "Scrivi a [EMAIL] oppure vai su [link] Grazie"


def test_combinazione_dei_punteggi():
    assert combina_punteggi([20], None) == (20, False)            # solo URL
    assert combina_punteggi([], 55) == (55, False)                # solo testo
    assert combina_punteggi([20, 75], 30) == (75, False)          # vale il più alto
    assert combina_punteggi([45], 50) == (60, True)               # entrambi sospetti: +10
    assert combina_punteggi([95], 90) == (100, True)              # mai oltre 100


def _url_finto(url):
    punteggio = 80 if "truffa" in url else 10
    return {"punteggio": punteggio, "punteggio_dominio": punteggio, "punti_regole": 5,
            "segnali": [{"id": "prova_url", "punti": 5, "descrizione": "segnale url"}],
            "fattori_modello": [], "evidenziazioni": [{"inizio": 0, "fine": 4, "id": "prova_url",
                                                        "descrizione": "segnale url"}]}


def _testo_finto(testo):
    from backend.ml.regole_testo import estrai_link
    return {"punteggio": 50, "punteggio_modello": 45, "punti_regole": 10, "link": estrai_link(testo),
            "segnali": [{"id": "urgenza", "punti": 10, "descrizione": "fretta", "parole": ["subito"],
                         "posizioni": [[0, 6]]}],
            "frasi": [], "segmenti": [{"testo": testo, "motivi": [], "descrizioni": []}]}


def test_i_link_nel_testo_vengono_analizzati(monkeypatch):
    monkeypatch.setattr(analisi_combinata.analizzatore_url, "analizza_url", _url_finto)
    monkeypatch.setattr(analisi_combinata.analizzatore_testo, "analizza_testo", _testo_finto)
    esito = analisi_combinata.analizza(None, "Subito! Vai su http://truffa.xyz/login oppure www.unibo.it")
    assert esito["punteggio_url"] == 80
    assert esito["punteggio_testo"] == 50
    assert esito["punteggio"] == 90          # 80 (il più alto) + 10 di concordanza
    assert esito["verdetto"] == "Pericoloso"
    origini = {s["origine"] for s in esito["segnali"]}
    assert "link nel testo: http://truffa.xyz/login" in origini
    assert "testo" in origini


def test_link_uguale_all_url_inserito_non_viene_ripetuto(monkeypatch):
    chiamate = []
    monkeypatch.setattr(analisi_combinata.analizzatore_url, "analizza_url",
                        lambda u: chiamate.append(u) or _url_finto(u))
    monkeypatch.setattr(analisi_combinata.analizzatore_testo, "analizza_testo", _testo_finto)
    analisi_combinata.analizza("https://www.unibo.it", "Guarda https://unibo.it/pagina")
    assert chiamate == ["https://www.unibo.it"]


def test_la_spiegazione_ha_una_scheda_per_ogni_link(monkeypatch):
    monkeypatch.setattr(analisi_combinata.analizzatore_url, "analizza_url", _url_finto)
    monkeypatch.setattr(analisi_combinata.analizzatore_testo, "analizza_testo", _testo_finto)
    esito = analisi_combinata.analizza("https://www.unibo.it", "Subito! Vai su http://truffa.xyz/login")
    schede = esito["spiegazione"]["url"]
    assert [s["indirizzo"] for s in schede] == ["https://www.unibo.it", "http://truffa.xyz/login"]
    assert schede[1]["segmenti"][0] == {"testo": "http", "motivi": ["prova_url"], "descrizioni": ["segnale url"]}
    assert esito["spiegazione"]["testo"]["punteggio"] == 50
    assert esito["spiegazione"]["bonus_concordanza"] is True
    # il link pericoloso è evidenziato anche dentro il testo
    evidenziati = {x["testo"]: x["motivi"] for x in esito["spiegazione"]["testo"]["segmenti"] if x["motivi"]}
    assert evidenziati["http://truffa.xyz/login"] == ["link_sospetto"]
    # La risposta deve rispettare lo schema delle API
    from backend.schemas import RisultatoAnalisi
    RisultatoAnalisi(id=1, creata_il="x", url="u", testo="t", **esito)
