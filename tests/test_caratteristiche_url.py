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


def test_hosting_gratuito_e_consonanti():
    c = estrai_caratteristiche("https://jumptruegallery.000webhostapp.com/download")
    assert c["hosting_gratuito"] == 1
    assert estrai_caratteristiche("https://kwan078lj.web.app")["hosting_gratuito"] == 1
    assert estrai_caratteristiche("https://www.unibo.it")["hosting_gratuito"] == 0
    assert estrai_caratteristiche("https://xkqztw.com")["max_consonanti_consecutive"] == 6


def test_caratteristiche_dominio_ignorano_percorso_e_www():
    from backend.ml.caratteristiche_url import CARATTERISTICHE_DOMINIO, caratteristiche_dominio
    a = caratteristiche_dominio("https://www.unibo.it")
    b = caratteristiche_dominio("http://unibo.it/it/didattica/login?id=5")
    assert a == b  # stesso sito -> stesse caratteristiche
    assert list(a) == CARATTERISTICHE_DOMINIO


def test_host_normalizzato():
    from backend.ml.caratteristiche_url import host_normalizzato
    assert host_normalizzato("https://WWW.Sito.IT/pagina") == "sito.it"
    assert host_normalizzato("sito.it") == "sito.it"
    assert host_normalizzato("http://[::1]/x") == "::1"


# ---------- Correzioni dopo il test indipendente del 4 dicembre ----------

def test_estensioni_in_due_parti():
    from backend.ml.caratteristiche_url import dominio_registrato
    assert dominio_registrato("roblox.com.ss") == "roblox.com.ss"
    assert dominio_registrato("www.bbc.co.uk") == "bbc.co.uk"
    assert dominio_registrato("mail.google.com") == "google.com"


def test_marchio_su_estensione_insolita():
    assert estrai_caratteristiche("https://roblox.com.ss/users/1/profile")["marchio_fuori_posto"] == 1
    assert estrai_caratteristiche("https://www.roblox.et/users/1/profile")["marchio_fuori_posto"] == 1
    assert estrai_caratteristiche("https://www.roblox.com/users/1/profile")["marchio_fuori_posto"] == 0
    assert estrai_caratteristiche("https://firebase.googleapis.com/")["marchio_fuori_posto"] == 0


def test_marchio_storpiato():
    assert estrai_caratteristiche("https://robiox.com.gr/users/1")["marchio_storpiato"] == 1
    assert estrai_caratteristiche("https://paypa1-sicurezza.com/")["marchio_storpiato"] == 1
    assert estrai_caratteristiche("https://www.netfiix.com/")["marchio_storpiato"] == 1
    # parole italiane normali NON devono essere scambiate per marchi storpiati
    assert estrai_caratteristiche("https://posta.libero.it/")["marchio_storpiato"] == 0
    assert estrai_caratteristiche("https://www.paypal.com/")["marchio_storpiato"] == 0


def test_punycode_misto_e_alfabeti_stranieri():
    assert estrai_caratteristiche("https://xn--pypal-4ve.com/")["punycode_misto"] == 1   # pаypal con 'а' cirillica
    assert estrai_caratteristiche("https://xn--80ahmohdapg.xn--80asehdb/")["punycode_misto"] == 0  # tutto cirillico
    assert estrai_caratteristiche("https://xn--83cavk5j.com/")["punycode_misto"] == 0  # tutto thailandese


def test_il_modello_vede_solo_il_dominio_registrato():
    from backend.ml.caratteristiche_url import caratteristiche_dominio
    assert caratteristiche_dominio("https://servizi.inps.it/a/b") == caratteristiche_dominio("https://www.inps.it")


# ---------- Correzioni dopo il secondo test indipendente (7 dicembre) ----------

def test_estensione_cloud_non_e_icloud_storpiato():
    assert estrai_caratteristiche("https://adaptiva.cloud/")["marchio_storpiato"] == 0
    assert estrai_caratteristiche("https://timeweb.cloud/")["marchio_storpiato"] == 0


def test_marchio_non_trovato_dentro_altre_parole():
    assert estrai_caratteristiche("https://badnessgimmickposted.com/")["marchio_fuori_posto"] == 0
    assert estrai_caratteristiche("https://pineapple.com/")["marchio_fuori_posto"] == 0
    assert estrai_caratteristiche("https://posteitaliane-verifica.com/")["marchio_fuori_posto"] == 1
    assert estrai_caratteristiche("https://mypaypal-login.xyz/")["marchio_fuori_posto"] == 1


def test_estensioni_di_proprieta_dei_marchi():
    assert estrai_caratteristiche("https://research.google/")["marchio_fuori_posto"] == 0
    assert estrai_caratteristiche("https://microsoft365.com/")["marchio_fuori_posto"] == 0


# ---------- Versione 3.1: domini ufficiali ed estensioni riservate (8 dicembre) ----------

def test_estensioni_riservate_agli_enti_pubblici():
    assert estrai_caratteristiche("https://servizi.agenziaentrateriscossione.gov.it/")["marchio_fuori_posto"] == 0
    assert estrai_caratteristiche("https://www.service-public.gouv.fr/")["marchio_fuori_posto"] == 0
    # ma un sito qualsiasi con il nome dell'ente resta sospetto
    assert estrai_caratteristiche("https://agenziaentrate-rimborsi.com/")["marchio_fuori_posto"] == 1


def test_altri_domini_ufficiali_dei_marchi():
    for url in ["https://m.media-amazon.com/", "https://mail.onmicrosoft.com/",
                "https://login.microsoftonline.us/", "https://discordsays.com/"]:
        assert estrai_caratteristiche(url)["marchio_fuori_posto"] == 0, url
    # le imitazioni restano imitazioni
    assert estrai_caratteristiche("https://facebook-hardware.com/")["marchio_fuori_posto"] == 1
    assert estrai_caratteristiche("https://whatsapp-plus.info/")["marchio_fuori_posto"] == 1


def test_la_descrizione_delle_parole_sospette_cita_solo_parole_dell_elenco():
    import re
    from backend.ml.caratteristiche_url import DESCRIZIONI, PAROLE_SOSPETTE
    esempi = re.search(r"\((.*)\.\.\.\)", DESCRIZIONI["num_parole_sospette"]).group(1).split(", ")
    assert esempi and all(parola in PAROLE_SOSPETTE for parola in esempi)
