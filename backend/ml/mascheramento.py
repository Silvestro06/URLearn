"""Mascheramento dei DATI PERSONALI prima di analizzare, salvare o mandare un testo all'LLM (RNF-16, RNF-17).

Esempio: "Ciao Marco, chiamami al 333 1234567" -> "Ciao [NOME], chiamami al [TELEFONO]"

Si usa lo stesso mascheramento anche per preparare i testi di addestramento, così il modello
vede i dati sempre nello stesso modo (niente "training-serving skew").

LIMITI (da dichiarare nella relazione): è un mascheramento basato su regole. I nomi vengono
riconosciuti solo dopo un saluto ("Gentile Mario Rossi") o in una firma ("A presto, Giulia");
un nome scritto altrove nel testo non viene nascosto.
"""
import re
from collections import Counter

from backend.ml.regole_testo import ESPRESSIONE_LINK

# Nome mostrato all'utente per ogni tipo di dato nascosto
NOMI_TIPI = {
    "email": "indirizzo email", "iban": "IBAN", "carta": "numero di carta", "codice_fiscale": "codice fiscale",
    "telefono": "numero di telefono", "codice": "codice numerico", "nome": "nome",
}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b")
_CARTA = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
_CODICE_FISCALE = re.compile(r"\b[A-Za-z]{6}\d{2}[A-Za-z]\d{2}[A-Za-z]\d{3}[A-Za-z]\b")
_TELEFONI = [
    re.compile(r"(?<![\w+])(?:\+|00)\d{1,3}[\s./-]?(?:\d[\s./-]?){6,12}\d(?!\d)"),  # internazionale: +39 ...
    re.compile(r"\b3\d{2}[\s./-]?\d{3}[\s./-]?\d{3,4}\b"),                            # cellulare: 333 1234567
    re.compile(r"\b80[0-3][\s./-]?\d{3}[\s./-]?\d{3,4}\b"),                           # numero verde: 800 123 456
    re.compile(r"\b0\d{1,3}[\s./-]?\d{5,8}\b"),                                       # fisso: 080 1234567
]
_CODICE = re.compile(r"(?<![\d.,])\b\d{5,8}\b(?![.,]\d)")  # codici OTP, PIN lunghi, numeri di pratica

_SALUTO = r"(?i:gentil(?:e|issim[oa])|car[oaie]|ciao|salve|buongiorno|buonasera|egregi[oa]|spettabile|dear|hi|hello)"
_TITOLO = r"(?:(?:Sig|Dott|Prof|Ing|Avv)\.(?:ra|ssa)?\s+)?"
_NOME_PROPRIO = r"[A-ZÀ-Ý][a-zà-ÿ']+(?:\s+[A-ZÀ-Ý][a-zà-ÿ']+){0,2}"
_DOPO_SALUTO = re.compile(rf"\b({_SALUTO}\s+{_TITOLO})({_NOME_PROPRIO})")
_FIRMA = re.compile(
    r"(?i:cordiali saluti|distinti saluti|un saluto|saluti|a presto|un abbraccio|best regards|regards|thanks|cheers)"
    rf"([,.!]?\s*{_TITOLO})([A-ZÀ-Ý][a-zà-ÿ']+(?:\s+[A-ZÀ-Ý][a-zà-ÿ']+)?)(?=\s*(?:$|\n|[.!]))"
)
# Parole con la maiuscola dopo un saluto che NON sono nomi ("Gentile Cliente")
_NON_NOMI = {
    "cliente", "clienti", "utente", "utenti", "titolare", "studente", "studentessa", "socio", "collega",
    "colleghi", "tutti", "amico", "amica", "signore", "signora", "customer", "user", "member", "sir",
    "madam", "friend", "team", "all", "there", "mamma", "papà", "nonna", "nonno",
}


def _luhn_valido(cifre: str) -> bool:
    """Controllo di Luhn: la formula che le carte di pagamento rispettano (riduce i falsi allarmi)."""
    totale = 0
    for posizione, cifra in enumerate(reversed(cifre)):
        valore = int(cifra)
        if posizione % 2 == 1:
            valore = valore * 2 - 9 if valore > 4 else valore * 2
        totale += valore
    return totale % 10 == 0


def _maschera_pezzo(testo: str, conteggi: Counter) -> str:
    """Maschera un pezzo di testo SENZA link."""
    def sostituisci(espressione, segnaposto, tipo, testo, controllo=None):
        def una(trovato):
            if controllo and not controllo(trovato.group(0)):
                return trovato.group(0)
            conteggi[tipo] += 1
            return segnaposto
        return espressione.sub(una, testo)

    testo = sostituisci(_EMAIL, "[EMAIL]", "email", testo)
    testo = sostituisci(_IBAN, "[IBAN]", "iban", testo)
    testo = sostituisci(_CARTA, "[CARTA]", "carta", testo,
                        controllo=lambda t: 13 <= len(re.sub(r"\D", "", t)) <= 19 and _luhn_valido(re.sub(r"\D", "", t)))
    testo = sostituisci(_CODICE_FISCALE, "[CODICE FISCALE]", "codice_fiscale", testo)
    for espressione in _TELEFONI:
        testo = sostituisci(espressione, "[TELEFONO]", "telefono", testo)
    testo = sostituisci(_CODICE, "[CODICE]", "codice", testo)

    def nome(trovato):
        """Sostituisce il nome (gruppo 2) e lascia com'è tutto ciò che lo precede (saluto, titolo)."""
        if trovato.group(2).split()[0].lower() in _NON_NOMI:
            return trovato.group(0)
        conteggi["nome"] += 1
        prima_del_nome = trovato.group(0)[: trovato.start(2) - trovato.start(0)]
        return prima_del_nome + "[NOME]"

    testo = _DOPO_SALUTO.sub(nome, testo)  # "Gentile Mario Rossi" -> "Gentile [NOME]"
    testo = _FIRMA.sub(nome, testo)        # "A presto, Giulia"    -> "A presto, [NOME]"
    return testo


def maschera_url(url: str) -> tuple[str, dict]:
    """In un indirizzo nascondiamo solo le email nel percorso e nei parametri (es. ?email=mario@x.it).

    Il nome del sito NON si tocca: serve all'analisi (es. in www.banca.it@truffa.ru la @ è un trucco).
    """
    conteggi = Counter()
    inizio = url.index("://") + 3 if "://" in url else 0
    fine_sito = min([p for p in (url.find(c, inizio) for c in "/?#") if p >= 0], default=len(url))

    def email(trovato):
        conteggi["email"] += 1
        return "[EMAIL]"
    return url[:fine_sito] + _EMAIL.sub(email, url[fine_sito:]), dict(conteggi)


def maschera_dati_personali(testo: str) -> tuple[str, dict]:
    """Restituisce (testo mascherato, {tipo: quanti}). I link restano intatti (tranne le email al loro interno)."""
    conteggi = Counter()
    pezzi, ultimo = [], 0
    for link in ESPRESSIONE_LINK.finditer(testo):
        pezzi.append(_maschera_pezzo(testo[ultimo:link.start()], conteggi))
        link_mascherato, nel_link = maschera_url(link.group(0))
        conteggi.update(nel_link)
        pezzi.append(link_mascherato)
        ultimo = link.end()
    pezzi.append(_maschera_pezzo(testo[ultimo:], conteggi))
    return "".join(pezzi), dict(conteggi)


def descrivi_dati_nascosti(conteggi: dict) -> str:
    """Es. {"telefono": 2, "email": 1} -> "2 numeri di telefono, 1 indirizzo email"."""
    plurali = {"indirizzo email": "indirizzi email", "numero di carta": "numeri di carta",
               "codice fiscale": "codici fiscali", "numero di telefono": "numeri di telefono",
               "codice numerico": "codici numerici", "nome": "nomi", "IBAN": "IBAN"}
    parti = []
    for tipo, quanti in conteggi.items():
        nome = NOMI_TIPI.get(tipo, tipo)
        parti.append(f"{quanti} {nome if quanti == 1 else plurali.get(nome, nome)}")
    return ", ".join(parti)
