"""Test delle spiegazioni: segmenti, evidenziazioni degli URL, occlusione delle frasi, fattori SHAP."""
from backend.ml.analizzatore_testo import contributi_frasi, dividi_in_frasi
from backend.ml.analizzatore_url import fattori_modello
from backend.ml.evidenzia_url import evidenziazioni_url
from backend.ml.evidenziazioni import segmenta
from backend.ml.regole_url import segnali_resto_url


def evidenziati(url, fattori=()):
    """Comodità per i test: {testo evidenziato: [motivi]}."""
    segmenti = segmenta(url, evidenziazioni_url(url, segnali_resto_url(url), list(fattori)))
    return {s["testo"]: s["motivi"] for s in segmenti if s["motivi"]}


def test_segmenti_coprono_tutto_il_testo_anche_con_sovrapposizioni():
    testo = "abcdefghij"
    segmenti = segmenta(testo, [
        {"inizio": 2, "fine": 6, "id": "A", "descrizione": "a"},
        {"inizio": 4, "fine": 8, "id": "B", "descrizione": "b"},
    ])
    assert "".join(s["testo"] for s in segmenti) == testo
    assert [(s["testo"], s["motivi"]) for s in segmenti] == [
        ("ab", []), ("cd", ["A"]), ("ef", ["A", "B"]), ("gh", ["B"]), ("ij", []),
    ]


def test_posizioni_sbagliate_vengono_ignorate():
    assert segmenta("ciao", [{"inizio": 3, "fine": 99, "id": "X", "descrizione": "x"}]) == [
        {"testo": "ciao", "motivi": [], "descrizioni": []}]


def test_evidenziazioni_url_marchio_e_parole():
    e = evidenziati("http://poste-italiane-verifica.xyz/login.php")
    assert e["poste"] == ["marchio_imitato"]
    assert e["login"] == ["parole_sospette_percorso"]
    assert e["http"] == ["senza_https"]


def test_evidenziazioni_url_trucchi_di_indirizzo():
    assert evidenziati("http://www.banca.it@truffa.ru/")["www.banca.it@"] == ["chiocciola"]
    assert evidenziati("https://robiox.com.gr/users/1")["robiox"] == ["marchio_storpiato"]
    assert evidenziati("http://sito.com:8080/a")[":8080"] == ["porta_insolita"]
    assert evidenziati("https://sito.com/doc/fattura.exe")["fattura.exe"] == ["file_pericoloso"]


def test_evidenziazioni_url_senza_protocollo_e_con_ip():
    # i link trovati nei testi spesso non hanno "https://": le posizioni devono restare giuste
    assert evidenziati("www.posteitaliane-rimborso.top/conferma")["posteitaliane"] == ["marchio_imitato"]
    e = evidenziati("http://192.168.1.10/conto", [{"caratteristica": "tld_sospetto", "effetto": "aumenta il rischio"}])
    assert e["192.168.1.10"] == ["indirizzo_ip"]  # per un IP non c'è un'estensione da evidenziare


def test_fattori_del_modello_in_italiano_e_ordinati():
    fattori = fattori_modello(
        ["tld_sospetto", "num_cifre_nome", "lunghezza_tld"],
        {"tld_sospetto": 1, "num_cifre_nome": 0, "lunghezza_tld": 3},
        [1.5, -0.5, 0.05],
    )
    assert [f["caratteristica"] for f in fattori] == ["tld_sospetto", "num_cifre_nome"]  # 0.05 è troppo piccolo
    assert fattori[0]["valore"] == "sì" and fattori[0]["effetto"] == "aumenta il rischio"
    assert fattori[0]["forza"] == "forte"
    assert fattori[1]["effetto"] == "riduce il rischio" and fattori[1]["forza"] == "medio"


def test_divisione_in_frasi_rispetta_link_e_numeri():
    testo = "Il conto è sospeso. Paga 1.250,00 euro su http://sito.it/a.b oggi!\nGrazie."
    assert [testo[a:b] for a, b in dividi_in_frasi(testo)] == [
        "Il conto è sospeso.", "Paga 1.250,00 euro su http://sito.it/a.b oggi!", "Grazie."]


def test_occlusione_trova_la_frase_responsabile():
    testo = "Ciao. Il tuo conto è sospeso. A presto."
    finto = lambda testi: [90 if "sospeso" in t else 20 for t in testi]  # noqa: E731
    frasi = contributi_frasi(testo, finto, 90)
    assert [(f["testo"], f["punti"]) for f in frasi] == [("Il tuo conto è sospeso.", 70)]
    assert contributi_frasi("Una frase sola", finto, 90) == []


def test_frasi_vicine_con_pesi_diversi_non_vengono_unite():
    # Errore trovato l'8 dicembre: il peso della seconda frase spariva
    segmenti = segmenta("AB", [
        {"inizio": 0, "fine": 1, "id": "frase_sospetta", "descrizione": "72 punti"},
        {"inizio": 1, "fine": 2, "id": "frase_sospetta", "descrizione": "15 punti"},
    ])
    assert [s["descrizioni"] for s in segmenti] == [["72 punti"], ["15 punti"]]


def test_il_modello_evidenzia_solo_la_parte_precisa():
    fattori = [{"caratteristica": c, "effetto": "aumenta il rischio"}
               for c in ("num_trattini_nome", "num_parole_sospette", "marchio_fuori_posto", "num_cifre_nome")]
    e = evidenziati("https://poste-italiane-verifica24.com/", fattori)
    assert e["-"] == ["modello:num_trattini_nome"]
    assert e["verifica"] == ["modello:num_parole_sospette"]
    assert e["24"] == ["modello:num_cifre_nome"]
    assert e["poste"] == ["marchio_imitato"]  # il marchio lo evidenzia solo la regola, non anche il modello


def test_le_abbreviazioni_non_spezzano_le_frasi():
    # Trovato il 9 dicembre: "Conferma ordine n. 102-5543" veniva spezzata dopo "n."
    testo = "Oggetto: Conferma ordine n. 102-5543. Gentile Sig. Rossi, grazie. A presto."
    assert [testo[a:b] for a, b in dividi_in_frasi(testo)] == [
        "Oggetto: Conferma ordine n. 102-5543.", "Gentile Sig. Rossi, grazie.", "A presto."]
