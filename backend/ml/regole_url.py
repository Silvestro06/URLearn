"""Regole sul RESTO dell'indirizzo (tutto ciò che il modello di Machine Learning non guarda).

Il dataset di addestramento non permette di imparare in modo affidabile questi segnali
(vedi Tappa 4, parte 2), quindi li valutiamo con regole esplicite e punti dichiarati.
Versione 1 (4 dicembre 2026): punti fissati PRIMA del primo test indipendente.
Versione 2 (7 dicembre 2026): dopo il primo test, aggiunte le regole marchio_storpiato,
hosting_gratuito e molti_sottodomini; marchio_imitato portato da 25 a 35 punti; la regola
punycode scatta solo se il nome mescola alfabeti diversi.
Versione 3 (7 dicembre 2026): corretti due errori (estensione .cloud scambiata per "icloud";
marchi trovati dentro altre parole, es. "posted" -> "poste"); estensioni di marchio (.google);
nuove regole email_nel_link e cartella_wordpress; altri servizi di hosting e accorciatori.
Versione 3.1 (8 dicembre 2026): solo correzioni di FATTI, nessuna regola nuova: altri domini
ufficiali dei marchi (es. media-amazon.com, onmicrosoft.com) ed estensioni riservate agli enti
pubblici (.gov.it, .edu...). Nel modello, soglia "Sospetto" al 4% di falsi allarmi (vedi
ml/addestra_modello_url.py).
Ogni versione va verificata su dati NUOVI.
"""
import re
from urllib.parse import urlparse

from backend.ml.caratteristiche_url import PAROLE_SOSPETTE, estrai_caratteristiche

SOTTODOMINI_MASSIMI = 3  # oltre questo numero (www escluso) l'indirizzo è insolitamente complicato

PUNTI_PAROLA_SOSPETTA = 8
MASSIMO_PUNTI_PAROLE = 24


def segnali_resto_url(url: str) -> list[dict]:
    """Restituisce l'elenco dei segnali di allarme trovati, ognuno con i suoi punti."""
    c = estrai_caratteristiche(url)
    if "://" not in url:
        url = "https://" + url
    parti = urlparse(url)
    percorso_e_parametri = (parti.path + "?" + parti.query).lower()
    host = (parti.hostname or "").lower()
    sottodomini = c["num_sottodomini"] - int(host.startswith("www."))

    regole = [
        ("chiocciola", c["ha_chiocciola"], 30,
         "L'indirizzo contiene il simbolo @: tutto ciò che sta prima viene ignorato dal browser"),
        ("indirizzo_ip", c["dominio_e_ip"], 35,
         "Il sito è indicato con un numero (indirizzo IP) invece che con un nome"),
        ("punycode", c["punycode_misto"], 25,
         "Il nome del sito mescola lettere normali e caratteri di altri alfabeti che le imitano"),
        ("marchio_imitato", c["marchio_fuori_posto"], 35,
         "Compare il nome di un marchio noto, ma il sito non è quello ufficiale"),
        ("marchio_storpiato", c["marchio_storpiato"], 35,
         "Il nome del sito assomiglia a quello di un marchio noto, ma con una lettera diversa"),
        ("hosting_gratuito", c["hosting_gratuito"], 15,
         "Il sito è ospitato su un servizio gratuito dove chiunque può creare pagine in pochi minuti"),
        ("molti_sottodomini", int(sottodomini > SOTTODOMINI_MASSIMI), 10,
         "L'indirizzo ha molti sottodomini, un trucco per far sembrare vero un sito falso"),
        ("accorciatore", c["e_accorciatore"], 20,
         "Il link è accorciato e nasconde la vera destinazione"),
        ("file_pericoloso", c["file_pericoloso"], 30,
         "Il link scarica un file che potrebbe installare programmi dannosi"),
        ("doppio_slash", c["ha_doppio_slash"], 15,
         "L'indirizzo contiene '//' nel percorso: potrebbe reindirizzare verso un altro sito"),
        ("porta_insolita", c["ha_porta"], 15,
         "L'indirizzo usa una porta di rete insolita"),
        ("senza_https", 1 - c["usa_https"], 10,
         "La connessione non è cifrata (manca HTTPS)"),
        ("email_nel_link", int(bool(re.search(r"(e?mail=|[\w.+-]+@[\w-]+\.[a-z]{2,}|\[email\])", percorso_e_parametri))), 20,
         "Il link contiene un indirizzo email: spesso serve a precompilare una finta pagina di accesso"),
        ("cartella_wordpress", int(bool(re.search(r"/wp-(admin|content|includes)/", percorso_e_parametri))), 10,
         "Il link punta dentro le cartelle tecniche di un sito WordPress, spesso violato per ospitare truffe"),
        ("percorso_complesso", int(c["lunghezza_percorso"] > 100 or c["num_parametri"] > 4), 5,
         "L'indirizzo è molto lungo o pieno di parametri"),
    ]
    segnali = [
        {"id": codice, "punti": punti, "descrizione": testo}
        for codice, presente, punti, testo in regole if presente
    ]

    parole = [p for p in PAROLE_SOSPETTE if p in percorso_e_parametri]
    if parole:
        segnali.append({
            "id": "parole_sospette_percorso",
            "punti": min(PUNTI_PAROLA_SOSPETTA * len(parole), MASSIMO_PUNTI_PAROLE),
            "descrizione": "Nel link compaiono parole tipiche delle truffe: " + ", ".join(parole),
        })
    return segnali
