"""Test automatici: controllano che l'estrazione delle caratteristiche funzioni come previsto."""
from backend.ml.caratteristiche_url import NOMI_CARATTERISTICHE, estrai_caratteristiche


def test_restituisce_sempre_tutte_le_caratteristiche_nello_stesso_ordine():
    risultato = estrai_caratteristiche("https://www.esempio.it")
    assert list(risultato) == NOMI_CARATTERISTICHE


def test_sito_normale_non_ha_segnali_di_allarme():
    c = estrai_caratteristiche("https://www.unibo.it/it/didattica")
    assert c["usa_https"] == 1
    assert c["dominio_e_ip"] == 0
    assert c["tld_sospetto"] == 0
    assert c["marchio_fuori_posto"] == 0
    assert c["num_parole_sospette"] == 0


def test_indirizzo_ip_riconosciuto():
    c = estrai_caratteristiche("http://192.168.10.5/login.php")
    assert c["dominio_e_ip"] == 1
    assert c["usa_https"] == 0
    assert c["num_parole_sospette"] >= 1


def test_marchio_imitato():
    c = estrai_caratteristiche("https://poste-italiane-verifica.xyz/accesso")
    assert c["marchio_fuori_posto"] == 1
    assert c["tld_sospetto"] == 1
    assert c["num_trattini_dominio"] == 2


def test_marchio_ufficiale_non_e_fuori_posto():
    assert estrai_caratteristiche("https://www.paypal.com/it/home")["marchio_fuori_posto"] == 0
    assert estrai_caratteristiche("https://www.poste.it/")["marchio_fuori_posto"] == 0


def test_sottodomini_ingannevoli():
    # Il sito vero è "sito-falso.xyz": "login.paypal.com" sono solo sottodomini
    c = estrai_caratteristiche("https://login.paypal.com.sito-falso.xyz/")
    assert c["num_sottodomini"] == 3
    assert c["marchio_fuori_posto"] == 1


def test_chiocciola_e_accorciatore():
    assert estrai_caratteristiche("http://www.banca.it@truffa.ru/")["ha_chiocciola"] == 1
    assert estrai_caratteristiche("https://bit.ly/3abcXYZ")["e_accorciatore"] == 1


def test_punycode_e_file_pericoloso():
    assert estrai_caratteristiche("https://xn--pypal-4ve.com/")["ha_punycode"] == 1
    assert estrai_caratteristiche("http://sito.com/fattura.exe")["file_pericoloso"] == 1


def test_url_strani_non_fanno_crashare():
    for strano in ["sito.it", "http://a.it:abc/", "https://", "http://[::1]/x"]:
        risultato = estrai_caratteristiche(strano)
        assert len(risultato) == len(NOMI_CARATTERISTICHE)


def test_siti_ufficiali_di_altri_paesi_non_sono_fuori_posto():
    assert estrai_caratteristiche("https://www.amazon.it/")["marchio_fuori_posto"] == 0
    assert estrai_caratteristiche("https://www.amazon.co.uk/")["marchio_fuori_posto"] == 0
    assert estrai_caratteristiche("https://www.agenziaentrate.gov.it/portale")["marchio_fuori_posto"] == 0
    assert estrai_caratteristiche("https://amazon-rimborso.com/")["marchio_fuori_posto"] == 1
