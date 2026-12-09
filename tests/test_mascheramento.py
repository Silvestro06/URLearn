"""Test del mascheramento dei dati personali (RNF-16, RNF-17)."""
from backend.ml.mascheramento import descrivi_dati_nascosti, maschera_dati_personali, maschera_url


def m(testo):
    return maschera_dati_personali(testo)[0]


def test_email_iban_carta_codice_fiscale():
    assert m("Scrivi a mario.rossi@gmail.com") == "Scrivi a [EMAIL]"
    assert m("IBAN IT60X0542811101000000123456 intestato") == "IBAN [IBAN] intestato"
    assert m("IBAN IT60 X054 2811 1010 0000 0123 456.") == "IBAN [IBAN]."
    assert m("Carta 4111 1111 1111 1111 scade") == "Carta [CARTA] scade"
    assert m("CF: RSSMRA85T10A562S") == "CF: [CODICE FISCALE]"


def test_numeri_di_telefono():
    assert m("Chiamami al 333 1234567") == "Chiamami al [TELEFONO]"
    assert m("o al +39 333 123 4567 oppure 3331234567") == "o al [TELEFONO] oppure [TELEFONO]"
    assert m("Ufficio: 080 5443322, numero verde 800 123 456") == "Ufficio: [TELEFONO], numero verde [TELEFONO]"
    assert m("Call 09061701461 now") == "Call [TELEFONO] now"


def test_codici_numerici():
    assert m("Il tuo codice di verifica è 482913. Non condividerlo") == \
        "Il tuo codice di verifica è [CODICE]. Non condividerlo"


def test_importi_date_e_orari_non_vengono_toccati():
    testo = "Paga 1,99 EUR entro il 05/12/2026 alle 17:05. Ordine n. 102-5543, totale 1.250,00 euro, anno 2026."
    assert m(testo) == testo


def test_nomi_dopo_un_saluto_e_nelle_firme():
    assert m("Gentile Mario Rossi, la contattiamo") == "Gentile [NOME], la contattiamo"
    assert m("Ciao Marco, a che ora?") == "Ciao [NOME], a che ora?"
    assert m("Grazie, a presto.\nA presto, Francesco") == "Grazie, a presto.\nA presto, [NOME]"
    assert m("Cordiali saluti, Prof. Rossi") == "Cordiali saluti, Prof. [NOME]"
    # parole generiche e minuscole NON sono nomi
    assert m("Gentile cliente, Gentile Cliente, Ciao mamma, Ciao a tutti") == \
        "Gentile cliente, Gentile Cliente, Ciao mamma, Ciao a tutti"


def test_i_link_restano_intatti_tranne_le_email():
    testo = "Scrivi su https://wa.me/393331234567 o chiama 3331234567"
    assert m(testo) == "Scrivi su https://wa.me/393331234567 o chiama [TELEFONO]"
    assert m("Vai su http://sito.com/a?email=mario@x.it ora") == "Vai su http://sito.com/a?email=[EMAIL] ora"


def test_maschera_url_non_tocca_il_nome_del_sito():
    assert maschera_url("http://www.banca.it@truffa.ru/") == ("http://www.banca.it@truffa.ru/", {})
    assert maschera_url("https://s.com/x?email=a@b.it") == ("https://s.com/x?email=[EMAIL]", {"email": 1})


def test_conteggi_e_descrizione():
    testo, conteggi = maschera_dati_personali("Ciao Anna, chiama 333 1234567 o 333 7654321, mail a@b.it")
    assert conteggi == {"email": 1, "telefono": 2, "nome": 1}
    assert descrivi_dati_nascosti(conteggi) == "1 indirizzo email, 2 numeri di telefono, 1 nome"
