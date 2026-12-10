"""Test delle regole sul testo dei messaggi."""
from backend.ml.regole_testo import estrai_link, segnali_testo


def codici(testo):
    return {s["id"] for s in segnali_testo(testo)}


def test_messaggio_normale_senza_segnali():
    assert codici("Ciao Marco, ci vediamo domani alle 18 in biblioteca per il progetto.") == set()


def test_sms_tipico_di_phishing_italiano():
    sms = ("Gentile cliente, il suo conto è stato sospeso per attività sospette. "
           "Verifica i tuoi dati entro 24 ore cliccando qui: http://pst-verifica.info/a1")
    trovati = codici(sms)
    assert {"saluto_generico", "minaccia", "urgenza", "richiesta_dati"} <= trovati


def test_email_tipica_di_phishing_inglese():
    email = "Dear customer, your account has been suspended. Click here to verify your account immediately."
    assert {"saluto_generico", "minaccia", "invito_al_click", "richiesta_dati", "urgenza"} <= codici(email)


def test_maiuscole_e_minuscole_non_contano():
    assert "esca_denaro" in codici("HAI VINTO UN PREMIO!")


def test_posizioni_per_evidenziare():
    testo = "Il tuo pacco in giacenza ti aspetta"
    segnale = [s for s in segnali_testo(testo) if s["id"] == "esca_denaro"][0]
    inizio, fine = segnale["posizioni"][0]
    assert testo[inizio:fine].lower() == "pacco in giacenza"


def test_estrazione_dei_link():
    testo = "Vai su https://www.poste.it/accesso. Oppure www.sito-strano.xyz/login, grazie!"
    assert estrai_link(testo) == ["https://www.poste.it/accesso", "www.sito-strano.xyz/login"]


def test_la_descrizione_cita_le_parole_trovate():
    # Prima la descrizione parlava di "password e carta" anche quando il messaggio non le nominava
    segnali = segnali_testo("Your PayPal account has been limited. Confirm your identity within 24 hours.")
    richiesta = [s for s in segnali if s["id"] == "richiesta_dati"][0]
    assert "«confirm your identity»" in richiesta["descrizione"]
    assert "password" not in richiesta["descrizione"].lower()
    assert "carta" not in richiesta["descrizione"].lower()


def test_in_sospeso_non_e_una_minaccia():
    # "fattura in sospeso" vuol dire "da pagare": non parla di un conto sospeso
    assert not [s for s in segnali_testo("Oggetto: Fattura n. 4471 in sospeso") if s["id"] == "minaccia"]
    minacce = [s for s in segnali_testo("Pagamento In sospeso: il tuo conto è stato sospeso") if s["id"] == "minaccia"]
    assert len(minacce) == 1 and len(minacce[0]["posizioni"]) == 1   # solo il secondo "sospeso"
