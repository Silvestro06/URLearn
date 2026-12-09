"""Dove si trovano, dentro l'indirizzo, le parti che hanno fatto scattare un segnale (RF-08).

Le posizioni si riferiscono ESATTAMENTE alla stringa analizzata, così la pagina può
evidenziare i caratteri giusti. Ogni funzione restituisce coppie (inizio, fine).
"""
import re
from urllib.parse import urlsplit

from backend.ml.caratteristiche_url import (
    DESCRIZIONI, MARCHI, PAROLE_SOSPETTE, _e_ip, _marchio_presente, dominio_registrato, pezzi_storpiati,
)


class PartiUrl:
    """Le posizioni delle parti principali di un indirizzo: protocollo, nome del sito, percorso..."""

    def __init__(self, url: str):
        self.url = url
        self.minuscolo = url.lower()
        ha_protocollo = "://" in url
        parti = urlsplit(url if ha_protocollo else "https://" + url)
        spostamento = 0 if ha_protocollo else -len("https://")  # se manca "https://", lo togliamo dai conti

        self.protocollo = (0, len(parti.scheme)) if ha_protocollo else None
        inizio_netloc = len(parti.scheme) + 3 + spostamento
        self.netloc = (inizio_netloc, inizio_netloc + len(parti.netloc))
        netloc_minuscolo = parti.netloc.lower()
        self.host_testo = (parti.hostname or "").lower()

        chiocciola = netloc_minuscolo.rfind("@")
        self.prima_della_chiocciola = (inizio_netloc, inizio_netloc + chiocciola + 1) if chiocciola >= 0 else None
        posizione_host = netloc_minuscolo.find(self.host_testo, chiocciola + 1) if self.host_testo else -1
        self.host = (inizio_netloc + posizione_host, inizio_netloc + posizione_host + len(self.host_testo)) \
            if posizione_host >= 0 else None
        self.porta = (self.host[1], self.netloc[1]) if self.host and self.host[1] < self.netloc[1] else None
        self.resto = self.netloc[1]  # da qui iniziano percorso e parametri

        self.dominio = self.nome_sito = self.estensione = self.sottodomini = None
        if self.host and "." in self.host_testo and not _e_ip(self.host_testo):
            registrato = dominio_registrato(self.host_testo)
            inizio_dominio = self.host[1] - len(registrato)
            nome = registrato.split(".")[0]
            self.dominio = (inizio_dominio, self.host[1])
            self.nome_sito = (inizio_dominio, inizio_dominio + len(nome))
            self.estensione = (inizio_dominio + len(nome) + 1, self.host[1])
            inizio_sottodomini = self.host[0] + (4 if self.host_testo.startswith("www.") else 0)
            if inizio_sottodomini < inizio_dominio - 1:
                self.sottodomini = (inizio_sottodomini, inizio_dominio - 1)

    def cerca(self, espressione: str, da: int = 0) -> list[tuple[int, int]]:
        """Tutte le posizioni dell'espressione, cercando a partire dal carattere 'da'."""
        return [(m.start(), m.end()) for m in re.compile(espressione).finditer(self.minuscolo, da)]


def _posizioni_marchi(p: PartiUrl) -> list[tuple[int, int]]:
    posizioni = []
    for parola in re.finditer(r"[a-z0-9]+", p.minuscolo):
        if p.protocollo and parola.end() <= p.protocollo[1]:
            continue
        if any(_marchio_presente(marchio, [parola.group()]) for marchio in MARCHI):
            posizioni.append((parola.start(), parola.end()))
    return posizioni


def _posizioni_regola(id_regola: str, p: PartiUrl) -> list[tuple[int, int]]:
    """Per ogni regola, quali caratteri evidenziare."""
    if id_regola == "senza_https":
        return [p.protocollo] if p.protocollo else []
    if id_regola == "chiocciola":
        return [p.prima_della_chiocciola] if p.prima_della_chiocciola else []
    if id_regola in ("indirizzo_ip", "accorciatore"):
        return [p.host] if p.host else []
    if id_regola == "hosting_gratuito":
        return [p.dominio] if p.dominio else []
    if id_regola == "molti_sottodomini":
        return [p.sottodomini] if p.sottodomini else []
    if id_regola == "porta_insolita":
        return [p.porta] if p.porta else []
    if id_regola == "punycode":
        return p.cerca(r"xn--[a-z0-9-]+")
    if id_regola == "marchio_imitato":
        return _posizioni_marchi(p)
    if id_regola == "marchio_storpiato":
        return [pos for pezzo in pezzi_storpiati(p.host_testo) for pos in p.cerca(re.escape(pezzo))]
    if id_regola == "doppio_slash":
        return p.cerca(r"//", da=p.resto)
    if id_regola == "file_pericoloso":
        ultima_barra = p.minuscolo.rfind("/", p.resto)
        fine = len(p.url.split("?")[0].split("#")[0])
        return [(ultima_barra + 1, fine)] if ultima_barra >= 0 and ultima_barra + 1 < fine else []
    if id_regola == "email_nel_link":
        return p.cerca(r"e?mail=[^&#]*|[\w.+-]+@[\w-]+\.[a-z]{2,}|\[email\]", da=p.resto)
    if id_regola == "cartella_wordpress":
        return p.cerca(r"/wp-(?:admin|content|includes)/", da=p.resto)
    if id_regola == "parole_sospette_percorso":
        return [pos for parola in PAROLE_SOSPETTE for pos in p.cerca(re.escape(parola), da=p.resto)]
    return []  # es. percorso_complesso: riguarda tutto l'indirizzo, non una parte


def _dentro_nome_sito(p: PartiUrl, espressione: str) -> list[tuple[int, int]]:
    """Posizioni dell'espressione, ma solo dentro il nome registrato del sito."""
    if not p.nome_sito:
        return []
    inizio, fine = p.nome_sito
    return [(inizio + m.start(), inizio + m.end()) for m in re.finditer(espressione, p.minuscolo[inizio:fine])]


def _posizioni_fattore(caratteristica: str, p: PartiUrl) -> list[tuple[int, int]]:
    """Per ogni caratteristica del MODELLO, la parte più precisa possibile da evidenziare."""
    if caratteristica in ("tld_sospetto", "lunghezza_tld"):
        return [p.estensione] if p.estensione else []
    if caratteristica in ("lunghezza_nome_sito", "entropia_dominio"):
        return [p.nome_sito] if p.nome_sito else []
    if caratteristica == "num_trattini_nome":
        return _dentro_nome_sito(p, r"-")
    if caratteristica == "num_cifre_nome":
        return _dentro_nome_sito(p, r"\d+")
    if caratteristica == "num_parole_sospette":
        return [pos for parola in PAROLE_SOSPETTE for pos in _dentro_nome_sito(p, re.escape(parola))]
    if caratteristica == "max_consonanti_consecutive":
        gruppi = _dentro_nome_sito(p, r"[bcdfghjklmnpqrstvwxyz]+")
        return [max(gruppi, key=lambda g: g[1] - g[0])] if gruppi else []
    if caratteristica == "ha_punycode":
        return p.cerca(r"xn--[a-z0-9-]+")
    # marchio_fuori_posto e dominio_e_ip: li evidenziano già le regole corrispondenti
    return []


def evidenziazioni_url(url: str, segnali: list[dict], fattori_modello: list[dict]) -> list[dict]:
    p = PartiUrl(url)
    risultato = []
    for segnale in segnali:
        for inizio, fine in _posizioni_regola(segnale["id"], p):
            risultato.append({"inizio": inizio, "fine": fine, "id": segnale["id"],
                              "descrizione": segnale["descrizione"]})
    for fattore in fattori_modello:
        if fattore["effetto"] != "aumenta il rischio":
            continue
        for inizio, fine in _posizioni_fattore(fattore["caratteristica"], p):
            risultato.append({
                "inizio": inizio, "fine": fine, "id": f"modello:{fattore['caratteristica']}",
                "descrizione": f"Il modello di IA lo considera sospetto: {DESCRIZIONI[fattore['caratteristica']].lower()}",
            })
    return risultato
