"""Test dei contenuti della sezione Impara (Tappa 9, RF-16 e RF-17).

Controllano che il file delle lezioni sia scritto bene, che ogni lezione abbia un disegno e un
esempio da provare e, soprattutto, che OGNI segnale che URLearn può mostrare porti a una lezione
(RF-17): se domani aggiungiamo una regola e ci dimentichiamo di collegarla, questo test fallisce
e ce lo ricorda.
"""
import json
import re
from pathlib import Path

from backend.ml import regole_url
from backend.ml.caratteristiche_url import CARATTERISTICHE_DOMINIO
from backend.ml.regole_testo import CATEGORIE

FRONTEND = Path(__file__).parent.parent / "frontend"
DATI = json.loads((FRONTEND / "data" / "impara.json").read_text(encoding="utf-8"))

# Segnali che non vengono da una regola ma dal modello o dall'analisi combinata
ALTRI_SEGNALI = {"frase_sospetta", "link_sospetto", "contenuto_sospetto", "nome_sito_sospetto", "concordanza"}


def segnali_possibili() -> set[str]:
    regole_indirizzo = set(re.findall(r'\(\s*"([a-z_]+)",', Path(regole_url.__file__).read_text(encoding="utf-8")))
    return set(CATEGORIE) | regole_indirizzo | {"parole_sospette_percorso"} | set(CARATTERISTICHE_DOMINIO) \
        | ALTRI_SEGNALI


def test_aree_scritte_bene():
    stile = (FRONTEND / "css" / "impara.css").read_text(encoding="utf-8")
    colori = set(re.findall(r"\n\.area-([a-z]+) \{", stile))
    assert len(DATI["categorie"]) == 4
    for area in DATI["categorie"]:
        assert re.fullmatch(r"[a-z]+", area["id"]), area["id"]         # usabile nell'indirizzo: area.html?area=trucchi
        assert area["titolo"] and area["breve"] and area["introduzione"]
        assert area["colore"] in colori                                # il colore esiste davvero nel CSS
        assert (FRONTEND / area["immagine"]).is_file()
        assert any(u["categoria"] == area["id"] for u in DATI["unita"])   # nessuna area vuota


def test_unita_scritte_bene():
    aree = {area["id"] for area in DATI["categorie"]}
    ids = [u["id"] for u in DATI["unita"]]
    assert len(ids) == len(set(ids))                                   # nessun doppione
    for unita in DATI["unita"]:
        assert re.fullmatch(r"[a-z_]+", unita["id"]), unita["id"]      # usabile come ancora: area.html?area=trucchi#id
        assert unita["categoria"] in aree
        assert unita["titolo"] and unita["in_breve"] and unita["paragrafi"] and unita["titolo_passi"]
        assert len(unita["indizi"]) >= 3 and len(unita["come_difendersi"]) >= 3, unita["id"]
        assert all(passo["titolo"] and passo["testo"] for passo in unita["passi"]) and len(unita["passi"]) == 3
        for termine in unita["termini"]:
            assert termine["nome"] and termine["spiegazione"]          # RNF-10: ogni termine tecnico è spiegato
        assert (FRONTEND / unita["immagine"]).is_file(), unita["immagine"]
        assert unita["immagine_alt"]                                   # RNF-09: il disegno è descritto a parole
        if "lo_sapevi" in unita:
            assert unita["lo_sapevi"]["fonte"]                         # un numero senza fonte non si scrive
    assert sum(u["categoria"] == "casi" for u in DATI["unita"]) >= 3   # RF-16: anche casi studio


# ---------------------------------------------------------------- Gli esempi da provare

def controlla_trova(prova):
    sospetti = [pezzo for pezzo in prova["pezzi"] if pezzo.get("indizio")]
    assert len(sospetti) >= 3 and all(pezzo["nota"] for pezzo in sospetti) and prova["finale"]
    assert any(pezzo.get("nota") and not pezzo.get("indizio") for pezzo in prova["pezzi"])   # anche parti innocue
    promessi = re.search(r"\d+", prova["titolo"])                      # "Trova i 4 trucchi": sono davvero 4?
    assert promessi and int(promessi.group()) == len(sospetti)


def controlla_scegli(prova):
    for domanda in prova["domande"]:
        assert domanda["testo"] and sum(bool(o.get("giusta")) for o in domanda["opzioni"]) == 1
        assert all(opzione["nota"] for opzione in domanda["opzioni"])   # anche chi sbaglia capisce il perché


def controlla_confronto(prova):
    assert len(prova["versioni"]) == 2 and all(v["nome"] and v["nota"] and v["pezzi"] for v in prova["versioni"])


def controlla_indirizzo(prova):
    for esempio in prova["esempi"]:
        assert sum(bool(p.get("indizio")) for p in esempio["pezzi"]) == 1 and all(p["nota"] for p in esempio["pezzi"])


def controlla_svela(prova):
    assert all(link["visibile"] and link["nascosto"] and link["nota"] for link in prova["link"])
    assert {link["male"] for link in prova["link"]} == {True, False}    # non tutti i link corti sono truffe


def controlla_soglia(prova):
    assert {m["truffa"] for m in prova["messaggi"]} == {True, False} and prova["nota"]
    # La lezione dice che nessuna soglia è perfetta: con questi punteggi deve essere vero
    for soglia in range(101):
        sfuggite = any(m["truffa"] and m["punteggio"] < soglia for m in prova["messaggi"])
        falsi_allarmi = any(not m["truffa"] and m["punteggio"] >= soglia for m in prova["messaggi"])
        assert sfuggite or falsi_allarmi, soglia


def controlla_storia(prova):
    """Ogni scelta porta a una scena che esiste, ogni scena si può raggiungere e ogni strada finisce."""
    scene, raggiunte, da_visitare = prova["scene"], set(), [prova["inizio"]]
    while da_visitare:
        nome = da_visitare.pop()
        if nome in raggiunte:
            continue
        raggiunte.add(nome)
        assert scene[nome]["testo"]
        if "scelte" in scene[nome]:
            assert len(scene[nome]["scelte"]) >= 2
            da_visitare += [scelta["vai"] for scelta in scene[nome]["scelte"]]
        else:
            assert scene[nome]["esito"] in ("bene", "male", "attento")
    assert raggiunte == set(scene)
    assert {"bene", "male"} <= {scena.get("esito") for scena in scene.values()}


CONTROLLI = {"trova": controlla_trova, "scegli": controlla_scegli, "confronto": controlla_confronto,
             "indirizzo": controlla_indirizzo, "svela": controlla_svela, "soglia": controlla_soglia,
             "storia": controlla_storia}


def test_ogni_lezione_ha_un_esempio_da_provare():
    disegnati = (FRONTEND / "js" / "interattivi.js").read_text(encoding="utf-8")
    for unita in DATI["unita"]:
        prova = unita["prova"]
        assert prova["titolo"]
        CONTROLLI[prova["tipo"]](prova)
        assert f"{prova['tipo']}: prova{prova['tipo'].capitalize()}" in disegnati   # la pagina sa disegnarlo


def test_che_cosa_fare_se_ci_si_e_cascati():
    assert len(DATI["soccorso"]["passi"]) >= 3
    for passo in DATI["soccorso"]["passi"]:
        assert passo["se"] and passo["fai"]
        assert passo.get("collegamento", "https://").startswith("https://")


# ---------------------------------------------------------------- Dai segnali alle lezioni (RF-17)

def test_ogni_segnale_porta_a_una_sola_unita():
    possibili = segnali_possibili()
    assert {"chiocciola", "accorciatore", "urgenza", "num_trattini_nome"} <= possibili   # la ricerca funziona
    collegati = [s for u in DATI["unita"] for s in u["segnali"]]
    assert len(collegati) == len(set(collegati)), "un segnale è collegato a più unità"
    assert set(collegati) <= possibili, f"segnali inesistenti: {set(collegati) - possibili}"
    assert possibili <= set(collegati), f"segnali senza unità formativa: {possibili - set(collegati)}"
