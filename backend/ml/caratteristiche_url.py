"""Estrazione delle caratteristiche (feature) da un URL.

ATTENZIONE: questo stesso file viene usato sia per ADDESTRARE il modello sia dal SERVER.
Così il modello vede i dati sempre nello stesso modo.

Analisi PURAMENTE LESSICALE (RNF-13): si legge solo il testo dell'indirizzo,
il sito non viene mai visitato.
"""
import ipaddress
import math
import re
from collections import Counter
from urllib.parse import urlparse

# Domini di primo livello economici, usati spesso nelle campagne di phishing
TLD_SOSPETTI = {
    "xyz", "top", "club", "online", "site", "live", "shop", "icu", "buzz", "cfd",
    "sbs", "click", "link", "rest", "monster", "cyou", "tk", "ml", "ga", "cf", "gq",
    "work", "support", "fun", "vip", "win", "loan", "info",
}

# Servizi che "accorciano" i link, nascondendo la vera destinazione
ACCORCIATORI = {
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "ow.ly",
    "rebrand.ly", "shorturl.at", "tiny.cc", "rb.gy", "s.id",
}

# Parole tipiche dei siti truffa (in inglese e in italiano)
PAROLE_SOSPETTE = [
    "login", "signin", "logon", "verify", "verifica", "account", "update", "aggiorna",
    "secure", "sicurezza", "banking", "conferma", "confirm", "password", "wallet",
    "sblocca", "unlock", "rimborso", "refund", "pagamento", "payment", "billing",
    "suspend", "sospeso", "webscr", "credential",
]

# Marchi spesso imitati -> nomi dei loro siti ufficiali (vale per qualsiasi estensione:
# "amazon" copre amazon.it, amazon.com, amazon.de...)
MARCHI = {
    "paypal": {"paypal"},
    "poste": {"poste", "posteitaliane"},
    "bancoposta": {"poste", "posteitaliane"},
    "intesa": {"intesasanpaolo"},
    "unicredit": {"unicredit"},
    "amazon": {"amazon"},
    "apple": {"apple"},
    "icloud": {"icloud", "apple"},
    "microsoft": {"microsoft", "microsoftonline", "live", "office"},
    "outlook": {"outlook", "live", "microsoft", "office"},
    "office365": {"office", "microsoft"},
    "google": {"google", "youtube", "gmail"},
    "netflix": {"netflix"},
    "facebook": {"facebook", "fb"},
    "instagram": {"instagram"},
    "whatsapp": {"whatsapp"},
    "inps": {"inps"},
    "agenziaentrate": {"agenziaentrate"},
    "nexi": {"nexi"},
    "dhl": {"dhl"},
    "brt": {"brt"},
}

# Suffissi composti da due parti (es. "co.uk"): servono per trovare il dominio registrato
SUFFISSI_DOPPI = {"co.uk", "com.br", "com.au", "co.jp", "co.in", "gov.it", "edu.it", "com.cn", "org.uk"}

# Servizi di hosting gratuito: chiunque può aprire un sito in pochi minuti, senza verifiche
HOSTING_GRATUITI = {
    "000webhostapp.com", "web.app", "firebaseapp.com", "weebly.com", "wixsite.com",
    "github.io", "blogspot.com", "netlify.app", "vercel.app", "pages.dev", "glitch.me",
    "ngrok.io", "ngrok-free.app", "herokuapp.com", "godaddysites.com", "webflow.io",
    "square.site", "duckdns.org", "replit.app", "workers.dev", "r2.dev", "framer.app",
}

ESTENSIONI_PERICOLOSE = (".exe", ".apk", ".scr", ".zip", ".rar", ".msi", ".bat", ".js", ".jar")

# Elenco ORDINATO delle caratteristiche, con una descrizione in italiano
# (le descrizioni le useremo per spiegare il verdetto all'utente).
DESCRIZIONI = {
    "lunghezza_url": "Lunghezza totale dell'indirizzo",
    "lunghezza_dominio": "Lunghezza del nome del sito",
    "lunghezza_nome_sito": "Lunghezza del nome registrato del sito (senza estensione)",
    "lunghezza_tld": "Lunghezza dell'estensione del sito (es. .it, .online)",
    "lunghezza_percorso": "Lunghezza della parte dopo il nome del sito",
    "num_sottodomini": "Numero di sottodomini (parti separate da punti prima del nome del sito)",
    "num_trattini_dominio": "Numero di trattini nel nome del sito",
    "num_cifre_dominio": "Numero di cifre nel nome del sito",
    "dominio_e_ip": "Il sito è indicato con un indirizzo numerico (IP) invece che con un nome",
    "usa_https": "L'indirizzo usa la connessione cifrata HTTPS",
    "ha_porta": "L'indirizzo specifica una porta di rete insolita",
    "ha_chiocciola": "L'indirizzo contiene il simbolo @, che può nascondere la vera destinazione",
    "ha_doppio_slash": "L'indirizzo contiene '//' nel percorso, un possibile reindirizzamento",
    "num_parametri": "Numero di parametri dopo il punto interrogativo",
    "num_caratteri_speciali": "Numero di simboli speciali (%, =, &, ~, _ ...)",
    "percentuale_cifre": "Percentuale di cifre nell'indirizzo",
    "entropia_dominio": "Casualità delle lettere nel nome del sito",
    "max_consonanti_consecutive": "Numero massimo di consonanti di fila nel nome (es. 'xkqzt')",
    "tld_sospetto": "Il sito usa un'estensione (es. .xyz, .top) spesso sfruttata dai truffatori",
    "ha_punycode": "Il nome del sito usa caratteri speciali che imitano lettere normali",
    "num_parole_sospette": "Numero di parole tipiche delle truffe (login, verifica, conto...)",
    "marchio_fuori_posto": "Il nome di un marchio noto compare, ma il sito non è quello ufficiale",
    "e_accorciatore": "L'indirizzo usa un servizio che accorcia i link e nasconde la destinazione",
    "hosting_gratuito": "Il sito è ospitato da un servizio gratuito dove chiunque può aprire pagine",
    "num_livelli_percorso": "Numero di cartelle nel percorso",
    "file_pericoloso": "L'indirizzo punta a un file scaricabile potenzialmente pericoloso",
}
NOMI_CARATTERISTICHE = list(DESCRIZIONI)

# Le caratteristiche che riguardano SOLO il nome del sito: sono quelle usate dal modello
# di Machine Learning (vedi la Tappa 4, parte 2, per il motivo).
CARATTERISTICHE_DOMINIO = [
    "lunghezza_dominio", "lunghezza_nome_sito", "lunghezza_tld", "num_sottodomini",
    "num_trattini_dominio", "num_cifre_dominio", "dominio_e_ip", "entropia_dominio",
    "max_consonanti_consecutive", "tld_sospetto", "ha_punycode", "num_parole_sospette",
    "marchio_fuori_posto", "e_accorciatore", "hosting_gratuito",
]


def _entropia(testo: str) -> float:
    """Misura quanto le lettere sono 'casuali': nomi inventati come 'xj4kq9z' hanno valori alti."""
    if not testo:
        return 0.0
    conteggi = Counter(testo)
    totale = len(testo)
    return -sum((n / totale) * math.log2(n / totale) for n in conteggi.values())


def _max_consonanti_consecutive(testo: str) -> int:
    gruppi = re.findall(r"[bcdfghjklmnpqrstvwxyz]+", testo.lower())
    return max((len(g) for g in gruppi), default=0)


def _e_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def dominio_registrato(host: str) -> str:
    """Da 'login.paypal.com.sito-falso.xyz' ricava 'sito-falso.xyz' (la parte che conta davvero)."""
    parti = host.split(".")
    if len(parti) >= 3 and ".".join(parti[-2:]) in SUFFISSI_DOPPI:
        return ".".join(parti[-3:])
    return ".".join(parti[-2:])


def estrai_caratteristiche(url: str) -> dict:
    """Restituisce un dizionario {nome_caratteristica: valore numerico}."""
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    parti = urlparse(url)
    host = (parti.hostname or "").lower()
    percorso = parti.path or ""
    url_minuscolo = url.lower()

    try:
        porta = parti.port
    except ValueError:  # porta scritta male, es. ':abc'
        porta = -1

    e_ip = _e_ip(host)
    dominio = "" if e_ip else dominio_registrato(host)
    num_sottodomini = 0 if e_ip else max(host.count(".") - dominio.count("."), 0)
    tld = host.rsplit(".", 1)[-1] if "." in host else ""

    nome_sito = dominio.split(".")[0] if dominio else ""  # "sito-falso.xyz" -> "sito-falso"
    marchio_fuori_posto = 0
    for marchio, nomi_ufficiali in MARCHI.items():
        if marchio in url_minuscolo and nome_sito not in nomi_ufficiali:
            marchio_fuori_posto = 1
            break

    valori = {
        "lunghezza_url": len(url),
        "lunghezza_dominio": len(host),
        "lunghezza_nome_sito": len(nome_sito),
        "lunghezza_tld": len(tld),
        "lunghezza_percorso": len(percorso),
        "num_sottodomini": num_sottodomini,
        "num_trattini_dominio": host.count("-"),
        "num_cifre_dominio": sum(c.isdigit() for c in host),
        "dominio_e_ip": int(e_ip),
        "usa_https": int(parti.scheme == "https"),
        "ha_porta": int(porta is not None and porta not in (80, 443)),
        "ha_chiocciola": int("@" in url),
        "ha_doppio_slash": int("//" in url.split("://", 1)[-1]),
        "num_parametri": len([p for p in re.split(r"[&;]", parti.query) if p]),
        "num_caratteri_speciali": sum(url.count(c) for c in "%=&~_!*$+"),
        "percentuale_cifre": round(100 * sum(c.isdigit() for c in url) / max(len(url), 1), 2),
        "entropia_dominio": round(_entropia(nome_sito or host), 3),
        "max_consonanti_consecutive": _max_consonanti_consecutive(nome_sito),
        "tld_sospetto": int(tld in TLD_SOSPETTI),
        "ha_punycode": int("xn--" in host),
        "num_parole_sospette": sum(p in url_minuscolo for p in PAROLE_SOSPETTE),
        "marchio_fuori_posto": marchio_fuori_posto,
        "e_accorciatore": int(host.removeprefix("www.") in ACCORCIATORI),
        "hosting_gratuito": int(dominio in HOSTING_GRATUITI),
        "num_livelli_percorso": percorso.count("/"),
        "file_pericoloso": int(percorso.lower().endswith(ESTENSIONI_PERICOLOSE)),
    }
    return {nome: valori[nome] for nome in NOMI_CARATTERISTICHE}


def host_normalizzato(url: str) -> str:
    """Solo il nome del sito, in minuscolo e senza 'www.' iniziale: 'https://WWW.Sito.it/a' -> 'sito.it'."""
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    return host.removeprefix("www.")


def caratteristiche_dominio(url: str) -> dict:
    """Le caratteristiche del SOLO nome del sito (percorso, parametri e 'www.' vengono ignorati)."""
    host = host_normalizzato(url)
    if ":" in host:  # indirizzo IPv6, va scritto tra parentesi quadre
        host = f"[{host}]"
    tutte = estrai_caratteristiche("https://" + host)
    return {nome: tutte[nome] for nome in CARATTERISTICHE_DOMINIO}
