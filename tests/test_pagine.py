"""Test delle pagine del sito: struttura, collegamenti, disegni, privacy e leggibilità.

Non aprono un browser: leggono i file della cartella frontend e controllano le regole che è facile
dimenticare quando si modifica una pagina. Non sostituiscono una prova fatta a mano.
"""
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

import pytest

from backend.ml.mascheramento import maschera_dati_personali

FRONTEND = Path(__file__).parent.parent / "frontend"
PAGINE = sorted(FRONTEND.glob("*.html"))
DISEGNI = sorted((FRONTEND / "img").rglob("*.svg"))
CSS = {file.name: file.read_text(encoding="utf-8") for file in (FRONTEND / "css").glob("*.css")}
JS = {file.name: file.read_text(encoding="utf-8") for file in (FRONTEND / "js").glob("*.js")}
ICONE = set(re.findall(r'<symbol id="([a-z]+)"', (FRONTEND / "img" / "icone.svg").read_text(encoding="utf-8")))


class Lettore(HTMLParser):
    """Raccoglie i tag di una pagina con i loro attributi: [("a", {"href": "..."}), ...]."""

    def __init__(self, html: str):
        super().__init__()
        self.tag: list[tuple[str, dict]] = []
        self.feed(html)

    def handle_starttag(self, nome, attributi):
        self.tag.append((nome, dict(attributi)))

    def tutti(self, *nomi) -> list[dict]:
        return [attributi for nome, attributi in self.tag if nome in nomi]


def leggi(pagina: Path) -> tuple[str, Lettore]:
    html = pagina.read_text(encoding="utf-8")
    return html, Lettore(html)


con_ogni_pagina = pytest.mark.parametrize("pagina", PAGINE, ids=lambda pagina: pagina.name)


# ---------------------------------------------------------------- Le pagine

def test_ci_sono_tutte_le_pagine():
    assert {p.name for p in PAGINE} == {"index.html", "analizza.html", "cronologia.html", "impara.html",
                                        "area.html", "privacy.html"}


@con_ogni_pagina
def test_struttura_accessibile(pagina):                              # RNF-09
    html, lettore = leggi(pagina)
    assert '<html lang="it">' in html                                # i lettori di schermo leggono in italiano
    assert 'name="viewport"' in html                                 # RNF-11: la pagina si adatta al telefono
    assert re.search(r"<title>[^<]{10,}</title>", html)
    assert html.count("<h1") == 1 and html.count("<main") == 1
    identificativi = [a["id"] for _, a in lettore.tag if "id" in a]
    assert len(identificativi) == len(set(identificativi)), "due elementi con lo stesso id"

    salto = next(a for a in lettore.tutti("a") if a.get("class") == "salta-al-contenuto")
    assert salto["href"].lstrip("#") in identificativi               # "Vai al contenuto" porta davvero da qualche parte
    assert all("alt" in immagine for immagine in lettore.tutti("img"))
    assert all("type" in bottone for bottone in lettore.tutti("button"))
    for campo in lettore.tutti("input", "textarea"):                 # ogni campo ha la sua etichetta
        assert campo.get("type") == "radio" or f'for="{campo["id"]}"' in html, campo


@con_ogni_pagina
def test_collegamenti_e_file_esistono(pagina):
    _, lettore = leggi(pagina)
    indirizzi = [a.get("href") or a.get("src") for a in lettore.tutti("a", "link", "img", "script")]
    for indirizzo in indirizzi:
        parti = urlsplit(indirizzo)
        if parti.scheme == "mailto":                                 # un indirizzo email da scrivere
            assert re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", parti.path), indirizzo
        elif parti.scheme:                                           # un altro sito: solo https, e solo da cliccare
            assert parti.scheme == "https"
            assert any(a.get("href") == indirizzo and "noopener" in a.get("rel", "") for a in lettore.tutti("a"))
        elif parti.path:
            assert (FRONTEND / parti.path).is_file(), f"{pagina.name}: {indirizzo} non esiste"


def test_nessuna_pagina_usa_i_file_della_vecchia_grafica():
    """Chi aveva aperto il sito prima della nuova grafica ha ancora i vecchi file nel browser: con lo stesso
    indirizzo li riuserebbe, e la pagina nuova apparirebbe rotta. Per questo stili e script hanno "?v=2"."""
    for pagina in PAGINE:
        _, lettore = leggi(pagina)
        file = [a.get("href") or a.get("src") for a in lettore.tutti("link", "script")]
        assert all(f.endswith("?v=2") for f in file if f.startswith(("css/", "js/"))), pagina.name
    usi = re.findall(r'"data/impara\.json[^"]*"', "".join(JS.values()))
    assert usi == ['"data/impara.json?v=2"']                         # scritto in un posto solo (comune.js)


def test_niente_arriva_da_altri_siti():
    """Caratteri, disegni e script sono tutti sul nostro server: aprendo URLearn nessun altro sito
    viene a sapere che lo stai usando (RNF-16), e il sito funziona anche senza Internet."""
    for nome, testo in {**CSS, **JS}.items():
        assert not re.search(r"@import|url\(\s*['\"]?(https?:)?//", testo), nome
        assert not re.search(r"fetch\(\s*['\"`]https?:", testo), nome
    for file in re.findall(r'url\("\.\./([^"]+)"\)', "".join(CSS.values())):
        assert (FRONTEND / file).is_file(), file
    assert (FRONTEND / "fonts" / "LICENZA-OFL.txt").is_file()        # RNF-24: caratteri con licenza libera


@con_ogni_pagina
def test_da_ogni_pagina_si_arriva_all_informativa(pagina):           # RNF-16
    _, lettore = leggi(pagina)
    if pagina.name != "privacy.html":
        assert any(a.get("href") == "privacy.html" for a in lettore.tutti("a"))


def test_le_icone_usate_esistono():
    usate = set()
    for pagina in PAGINE:
        usate |= set(re.findall(r'icone\.svg#([a-z]+)"', pagina.read_text(encoding="utf-8")))
    for codice in JS.values():
        usate |= set(re.findall(r'icona\("([a-z]+)"', codice))
        usate |= set(re.findall(r'creaBottone\("[^"]*", "([a-z]+)"', codice))
    assert usate and usate <= ICONE, usate - ICONE


@pytest.mark.parametrize("disegno", DISEGNI, ids=lambda file: str(file.relative_to(FRONTEND)))
def test_disegni_puliti(disegno):
    """Un file SVG è testo: può contenere anche programmi. I nostri contengono solo forme."""
    testo = disegno.read_text(encoding="utf-8")
    ElementTree.fromstring(testo)                                    # è scritto bene (altrimenti qui c'è un errore)
    assert not re.search(r"<script|<style|<foreignObject|\sstyle=|\son[a-z]+=|href=\"(?!#)", testo)


# ---------------------------------------------------------------- La scelta iniziale

def test_la_pagina_iniziale_propone_le_due_strade():
    _, lettore = leggi(FRONTEND / "index.html")
    destinazioni = [a["href"] for a in lettore.tutti("a") if "bottone-grande" in a.get("class", "")]
    assert destinazioni == ["analizza.html", "impara.html"]


@pytest.mark.parametrize("pagina, altra", [("analizza.html", "impara.html"), ("cronologia.html", "impara.html"),
                                           ("impara.html", "analizza.html"), ("area.html", "analizza.html")])
def test_in_alto_a_destra_si_passa_all_altra_modalita(pagina, altra):
    _, lettore = leggi(FRONTEND / pagina)
    assert [a["href"] for a in lettore.tutti("a") if "cambia-modo" in a.get("class", "")] == [altra]


# ---------------------------------------------------------------- Privacy

def test_l_esempio_della_privacy_e_quello_vero():
    """La pagina mostra un messaggio prima e dopo aver nascosto i dati: il "dopo" deve essere quello del server."""
    codice = re.search(r"const ESEMPIO = (\[.*?\]);", JS["privacy.js"], re.DOTALL).group(1)
    pezzi = json.loads(re.sub(r",\s*\]", "]", codice))               # tolta l'ultima virgola è una lista JSON
    prima = "".join(pezzo if isinstance(pezzo, str) else pezzo[0] for pezzo in pezzi)
    dopo = "".join(pezzo if isinstance(pezzo, str) else pezzo[1] for pezzo in pezzi)
    assert maschera_dati_personali(prima)[0] == dopo != prima


def test_l_informativa_dice_le_cose_essenziali():                    # GDPR, articolo 13
    testo = " ".join((FRONTEND / "privacy.html").read_text(encoding="utf-8").split())
    for parola in ("titolare del trattamento", "90 giorni", "urlearn_sessione", "articolo 6", "Garante",
                   "indirizzo IP", "intelligenza artificiale", "Ultimo aggiornamento", "mailto:"):
        assert parola in testo, parola
    assert not re.search(r"\[[a-z][^\]]*\]", testo)                  # niente parti rimaste da completare


# ---------------------------------------------------------------- Leggibilità dei colori (RNF-09, WCAG 2.1 AA)

COLORI = dict(re.findall(r"--([a-z-]+): (#[0-9a-f]{6});", CSS["style.css"]))


def contrasto(primo: str, secondo: str) -> float:
    """La formula delle WCAG: da 1 (stesso colore) a 21 (nero su bianco). Per i testi serve almeno 4,5."""
    def luminanza(colore):
        canali = [int(colore[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canali]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    chiaro, scuro = sorted((luminanza(primo), luminanza(secondo)), reverse=True)
    return (chiaro + 0.05) / (scuro + 0.05)


TESTO_SU_SFONDO = [
    ("notte", sfondo) for sfondo in ("bianco", "pesca", "pesca-forte", "mandarino", "corallo", "sole", "fucsia-chiaro",
                                     "acqua-chiara", "sicuro-chiaro", "sospetto", "sospetto-chiaro",
                                     "pericoloso-chiaro")
] + [
    ("bianco", sfondo) for sfondo in ("notte", "fucsia", "fucsia-scuro", "viola", "acqua", "sicuro", "pericoloso")
] + [
    ("notte-tenue", "bianco"), ("notte-tenue", "pesca"), ("notte-tenue", "fucsia-chiaro"),
    ("arancio-scuro", "bianco"), ("arancio-scuro", "pesca"), ("fucsia", "bianco"), ("fucsia", "pesca"),
    ("pericoloso", "bianco"), ("sicuro", "bianco"),
]


@pytest.mark.parametrize("testo, sfondo", TESTO_SU_SFONDO)
def test_i_testi_si_leggono_bene(testo, sfondo):
    assert contrasto(COLORI[testo], COLORI[sfondo]) >= 4.5


def test_i_bordi_dei_campi_si_vedono():                              # per i bordi serve almeno 3
    assert contrasto(COLORI["bordo"], COLORI["bianco"]) >= 3


def test_gli_otto_colori_delle_spiegazioni():
    tinte = re.findall(r"\.tinta-(\d) \{ --chiara: (#[0-9a-f]{6}); --forte: (#[0-9a-f]{6}); \}", CSS["analisi.css"])
    linee = re.findall(r"\.linea-(\d) \{ --linea-sotto: (#[0-9a-f]{6}); \}", CSS["analisi.css"])
    assert len(tinte) == len(linee) == int(re.search(r"COLORI_DISPONIBILI = (\d)", JS["spiegazione.js"]).group(1))
    for numero, chiara, forte in tinte:
        assert contrasto(COLORI["notte"], chiara) >= 4.5, f"testo sulla tinta {numero}"
        assert contrasto(COLORI["bianco"], forte) >= 4.5, f"numero {numero}"
    for numero, colore in linee:
        assert contrasto(colore, "#fffaf5") >= 3, f"linea {numero}"
