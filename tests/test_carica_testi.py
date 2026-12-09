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
