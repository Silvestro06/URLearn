"""Test delle regole sul resto dell'indirizzo e della scala del punteggio."""
from backend.ml.punteggio import probabilita_a_punteggio, verdetto_da_punteggio
from backend.ml.regole_url import segnali_resto_url


def codici(url):
    return {s["id"] for s in segnali_resto_url(url)}


def test_sito_normale_senza_segnali():
    assert codici("https://www.unibo.it/it/didattica") == set()


def test_segnali_tipici_del_phishing():
    assert "chiocciola" in codici("http://www.banca.it@truffa.ru/")
    assert "indirizzo_ip" in codici("http://192.168.1.10/conto")
    assert "accorciatore" in codici("https://bit.ly/abc")
    assert "file_pericoloso" in codici("https://sito.com/fattura.exe")
    assert "senza_https" in codici("http://sito.com/")
    assert "marchio_imitato" in codici("https://sito-qualsiasi.com/paypal/accesso")


def test_parole_sospette_solo_nel_percorso_con_tetto_massimo():
    segnali = segnali_resto_url("https://sito.com/login/verify/account/password/update")
    parole = [s for s in segnali if s["id"] == "parole_sospette_percorso"][0]
    assert parole["punti"] == 24  # tetto massimo, anche se le parole sono 5


def test_scala_del_punteggio():
    # le soglie del modello diventano esattamente 40 e 70
    assert round(probabilita_a_punteggio(0.30, 0.30, 0.80)) == 40
    assert round(probabilita_a_punteggio(0.80, 0.30, 0.80)) == 70
    assert round(probabilita_a_punteggio(0.0, 0.30, 0.80)) == 0
    assert round(probabilita_a_punteggio(1.0, 0.30, 0.80)) == 100


def test_verdetti():
    assert verdetto_da_punteggio(0) == "Sicuro"
    assert verdetto_da_punteggio(39) == "Sicuro"
    assert verdetto_da_punteggio(40) == "Sospetto"
    assert verdetto_da_punteggio(69) == "Sospetto"
    assert verdetto_da_punteggio(70) == "Pericoloso"


def test_nuove_regole():
    assert "marchio_storpiato" in codici("https://robiox.com.gr/users/1/profile")
    assert "hosting_gratuito" in codici("https://banca-sicura.000webhostapp.com/")
    assert "molti_sottodomini" in codici("https://login.secure.paypal.com.verifica.sito.xyz/")
    assert "molti_sottodomini" not in codici("https://www.didattica.unibo.it/")
    assert "punycode" not in codici("https://xn--80ahmohdapg.xn--80asehdb/")


def test_regole_versione_3():
    assert "email_nel_link" in codici("https://sito.com/index.php?email=mario@esempio.it")
    assert "cartella_wordpress" in codici("https://sito.com/wp-content/plugins/x/login.html")
    assert "hosting_gratuito" in codici("https://pagina123.gitbook.io/us")
    assert "accorciatore" in codici("https://goo.su/abc")


def test_email_nel_link_anche_se_gia_nascosta():
    assert "email_nel_link" in codici("https://sito.com/accesso/[EMAIL]")
