"""Test del caricamento dei file di test in italiano (anche quando sono salvati "male" da Excel)."""
import pandas as pd
import pytest

from ml import carica_testi as ct


@pytest.fixture
def cartella(tmp_path, monkeypatch):
    monkeypatch.setattr(ct, "CARTELLA_TEST", tmp_path)
    monkeypatch.setattr(ct, "FILE_TEST_V1", tmp_path / "testi_italiani.csv")
    return tmp_path


def test_trova_il_v2_anche_con_nomi_imperfetti(cartella):
    assert ct.cerca_test_v2() is None
    (cartella / "testi_italiani_v2.csv.csv").write_text("testo;phishing\nciao;0\n", encoding="utf-8")
    assert ct.cerca_test_v2().name == "testi_italiani_v2.csv.csv"
    (cartella / "~$testi_italiani_v2.xlsx").write_text("temporaneo di Excel")  # da ignorare
    assert ct.cerca_test_v2().name == "testi_italiani_v2.csv.csv"


def test_csv_di_excel_con_punto_e_virgola_codifica_windows_e_si_no(cartella):
    file = cartella / "Testi italiani v2.csv"
    file.write_bytes("Testo;Phishing;Tipo\nHai vinto, clicca qui!;sì;SMS\nCi vediamo alle 18, è confermato;no;sms\n;;\n"
                     .encode("cp1252"))
    dati = ct.carica_test_italiano(ct.cerca_test_v2())
    assert dati["testo"].tolist() == ["Hai vinto, clicca qui!", "Ci vediamo alle 18, è confermato"]  # riga vuota tolta
    assert dati["phishing"].tolist() == [1, 0]
    assert dati["tipo"].tolist() == ["sms", "sms"]


def test_file_excel_xlsx(cartella):
    pytest.importorskip("openpyxl")
    pd.DataFrame({"testo": ["Il tuo conto è bloccato", "Arrivo tra poco"], "phishing": [1, 0]}) \
        .to_excel(cartella / "testi_italiani_v2.xlsx", index=False)
    dati = ct.carica_test_italiano(ct.cerca_test_v2())
    assert dati["phishing"].tolist() == [1, 0] and dati["tipo"].tolist() == ["?", "?"]


def test_errori_spiegati_con_il_numero_di_riga(cartella):
    file = cartella / "testi_italiani_v2.csv"
    file.write_text("testo,phishing\nuno,1\ndue,forse\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="righe 3"):
        ct.carica_test_italiano(file)
    file.write_text("messaggio,etichetta\nuno,1\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="mancano le colonne"):
        ct.carica_test_italiano(file)


def test_file_di_test_elenca_v1_e_v2(cartella):
    (cartella / "testi_italiani.csv").write_text("testo,phishing\na,1\n", encoding="utf-8")
    assert [f.name for f in ct.file_di_test()] == ["testi_italiani.csv"]
    (cartella / "testi_italiani_v2.csv").write_text("testo,phishing\nb,0\n", encoding="utf-8")
    assert [f.name for f in ct.file_di_test()] == ["testi_italiani.csv", "testi_italiani_v2.csv"]


# ---------------------------------------------------------------- Test finale v3 (giro di miglioramento)

@pytest.fixture
def tre_test(cartella, monkeypatch):
    monkeypatch.setattr(ct, "REGISTRO_TEST_FINALE", cartella / "registro_test_finale.txt")
    (cartella / "testi_italiani.csv").write_text(
        "testo,phishing,tipo\nIl tuo codice di verifica è 482913. Non condividerlo con nessuno.,0,sms\n"
        "Hai vinto! Clicca su http://premio.xyz,1,sms\n", encoding="utf-8")
    (cartella / "testi_italiani_v2.csv").write_text("testo,phishing\nCiao a tutti ci vediamo alle 18,0\n",
                                                    encoding="utf-8")
    (cartella / "testi_italiani__v3.csv").write_text(        # due trattini bassi: va trovato lo stesso
        "testo;phishing;tipo\n"
        "Il tuo codice di verifica è 482914. Non condividerlo con nessuno!;0;sms\n"
        "SEGRETO-DEL-TEST-FINALE: conto bloccato, vai su www.banca-finta.com;1;sms\n"
        "Il tuo pacco arriva domani tra le 9 e le 13;0;sms\n", encoding="utf-8")
    return cartella


def test_il_test_finale_si_usa_solo_con_finale(tre_test):
    assert [f.name for f in ct.file_di_test()] == ["testi_italiani.csv", "testi_italiani_v2.csv"]
    assert [f.name for f in ct.file_di_test(finale=True)] == \
        ["testi_italiani.csv", "testi_italiani_v2.csv", "testi_italiani__v3.csv"]


def test_registro_del_test_finale(tre_test):
    assert ct.registra_uso_test_finale() is None              # prima volta
    prima = ct.REGISTRO_TEST_FINALE.read_text(encoding="utf-8").split(" ")[0]
    assert ct.registra_uso_test_finale() == prima              # la seconda volta ricorda la prima
    assert len(ct.REGISTRO_TEST_FINALE.read_text(encoding="utf-8").splitlines()) == 2


def test_il_controllo_mostra_link_e_quasi_doppioni_ma_non_i_testi(tre_test, capsys):
    ct.controlla_file_di_test()
    uscita = capsys.readouterr().out
    assert "testi_italiani__v3.csv: 3 messaggi (1 phishing, 2 legittimi) [TEST FINALE" in uscita
    assert "con un link (http... o www...): 1 phishing su 1, 0 legittimi su 2" in uscita
    assert "riga 2 ~ testi_italiani.csv riga 2" in uscita     # il codice di verifica quasi identico
    assert "SEGRETO-DEL-TEST-FINALE" not in uscita            # i messaggi non vengono mai stampati
    assert not ct.REGISTRO_TEST_FINALE.exists()               # il controllo NON consuma il test finale


def test_numero_di_riga_come_in_excel(cartella):
    file = cartella / "testi_italiani_v2.csv"
    file.write_text("testo,phishing\nuno,1\n,\ntre,0\n", encoding="utf-8")   # riga 3 vuota
    assert ct.carica_test_italiano(file)["riga"].tolist() == [2, 4]


def test_le_notifiche_del_secondo_giro_si_usano_solo_se_richiesto(tmp_path, monkeypatch):
    monkeypatch.setattr(ct, "CARTELLA", tmp_path)
    for nome in ct.FILE_EMAIL:
        (tmp_path / nome).write_text("subject,body,label\nCiao,Ci vediamo domani a pranzo,0\n", encoding="utf-8")
    (tmp_path / ct.FILE_SMS).write_text("ham\tArrivo tra dieci minuti\nspam\tHai vinto un premio, chiama ora\n",
                                        encoding="utf-8")
    (tmp_path / ct.FILE_SINTETICI).write_text("testo,phishing\nIl tuo ordine è stato spedito oggi,0\n", encoding="utf-8")
    (tmp_path / ct.FILE_NOTIFICHE).write_text("testo,phishing\nIl tuo codice di verifica è pronto,0\n", encoding="utf-8")

    assert "notifiche di servizi (Qwen, 2° giro)" not in set(ct.carica_tutti()["fonte"])        # esperimento scartato
    assert "notifiche di servizi (Qwen, 2° giro)" in set(ct.carica_tutti(con_notifiche=True)["fonte"])
    (tmp_path / ct.FILE_NOTIFICHE).unlink()
    with pytest.raises(SystemExit, match="genera_notifiche"):
        ct.carica_tutti(con_notifiche=True)
