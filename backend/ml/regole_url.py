"""Regole sul RESTO dell'indirizzo (tutto ciò che il modello di Machine Learning non guarda).

Il dataset di addestramento non permette di imparare in modo affidabile questi segnali
(vedi Tappa 4, parte 2), quindi li valutiamo con regole esplicite e punti dichiarati.
I punti sono stati fissati PRIMA della valutazione sul test indipendente.
"""
from urllib.parse import urlparse

from backend.ml.caratteristiche_url import PAROLE_SOSPETTE, estrai_caratteristiche

PUNTI_PAROLA_SOSPETTA = 8
MASSIMO_PUNTI_PAROLE = 24


def segnali_resto_url(url: str) -> list[dict]:
    """Restituisce l'elenco dei segnali di allarme trovati, ognuno con i suoi punti."""
    c = estrai_caratteristiche(url)
    if "://" not in url:
        url = "https://" + url
    parti = urlparse(url)
    percorso_e_parametri = (parti.path + "?" + parti.query).lower()

    regole = [
        ("chiocciola", c["ha_chiocciola"], 30,
         "L'indirizzo contiene il simbolo @: tutto ciò che sta prima viene ignorato dal browser"),
        ("indirizzo_ip", c["dominio_e_ip"], 35,
         "Il sito è indicato con un numero (indirizzo IP) invece che con un nome"),
        ("punycode", c["ha_punycode"], 25,
         "Il nome del sito usa caratteri speciali che possono imitare lettere normali"),
        ("marchio_imitato", c["marchio_fuori_posto"], 25,
         "Compare il nome di un marchio noto, ma il sito non è quello ufficiale"),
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
