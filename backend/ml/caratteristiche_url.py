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
    "goo.su", "t.ly", "v.gd", "clck.ru", "u.to", "cutt.us",
}

# Parole tipiche dei siti truffa (in inglese e in italiano)
PAROLE_SOSPETTE = [
    "login", "signin", "logon", "verify", "verifica", "account", "update", "aggiorna",
    "secure", "sicurezza", "banking", "conferma", "confirm", "password", "wallet",
    "sblocca", "unlock", "rimborso", "refund", "pagamento", "payment", "billing",
    "suspend", "sospeso", "webscr", "credential",
]

# Marchi spesso imitati -> nomi dei loro siti ufficiali.
# Un sito è considerato ufficiale solo se il NOME è tra questi E l'ESTENSIONE è tra le
# ESTENSIONI_UFFICIALI (così amazon.it e amazon.co.uk vanno bene, roblox.com.ss no).
MARCHI = {
    "paypal": {"paypal", "paypalobjects"},
    "poste": {"poste", "posteitaliane"},
    "bancoposta": {"poste", "posteitaliane"},
    "posteitaliane": {"poste", "posteitaliane"},
    "intesa": {"intesasanpaolo"},
    "unicredit": {"unicredit"},
    "amazon": {"amazon", "amazonaws", "media-amazon", "ssl-images-amazon", "amazon-adsystem"},
    "apple": {"apple"},
    "icloud": {"icloud", "apple"},
    "microsoft": {"microsoft", "microsoft365", "microsoftonline", "onmicrosoft", "microsoftpersonalcontent",
                  "sharepoint", "live", "office", "windows"},
    "outlook": {"outlook", "live", "microsoft", "office", "onmicrosoft"},
    "office365": {"office", "microsoft", "onmicrosoft"},
    "google": {"google", "googleapis", "gstatic", "googleusercontent", "youtube", "gmail"},
    "netflix": {"netflix"},
    "facebook": {"facebook", "fb", "fbcdn", "fbsbx"},
    "instagram": {"instagram"},
    "whatsapp": {"whatsapp"},
    "inps": {"inps"},
    "agenziaentrate": {"agenziaentrate", "agenziaentrateriscossione"},
    "nexi": {"nexi"},
    "dhl": {"dhl"},
    "brt": {"brt"},
    "roblox": {"roblox", "rbxcdn"},
    "steamcommunity": {"steamcommunity"},
    "steampowered": {"steampowered"},
    "discord": {"discord", "discordapp", "discordsays"},
    "binance": {"binance"},
    "coinbase": {"coinbase"},
    "metamask": {"metamask"},
    "linkedin": {"linkedin"},
    "telegram": {"telegram"},
    "spotify": {"spotify"},
    "ebay": {"ebay"},
    "dropbox": {"dropbox"},
    "docusign": {"docusign"},
    "wetransfer": {"wetransfer"},
    "fedex": {"fedex"},
}

# Estensioni che appartengono a un'azienda (es. research.google): solo lei può usarle
ESTENSIONI_DI_MARCHIO = {
    "google", "youtube", "gmail", "android", "microsoft", "office", "xbox", "windows", "bing",
    "azure", "amazon", "aws", "prime", "kindle", "apple", "netflix", "paypal",
}

ESTENSIONI_UFFICIALI = {
    "com", "it", "net", "org", "eu", "de", "fr", "es", "nl", "be", "ch", "at", "pt", "ie",
    "se", "pl", "ca", "co.uk", "com.br", "com.au", "co.jp", "gov.it", "io", "app", "tv", "me", "us",
}

# Estensioni RISERVATE a enti pubblici e università: un privato non può registrarle,
# quindi un marchio che compare in un sito con queste estensioni non è un'imitazione.
ESTENSIONI_RISERVATE = {"gov.it", "edu.it", "gov", "edu", "mil", "gov.uk", "ac.uk", "gouv.fr", "gob.es"}

# Per scoprire i nomi "storpiati" (es. paypa1, robiox) usiamo solo i marchi lunghi almeno
# 6 lettere, e confrontiamo solo pezzi di nome lunghi almeno 6 lettere: con quelli più corti
# ci sarebbero troppi falsi allarmi (poste -> posta, apple -> apply, icloud -> cloud).
MARCHI_DA_CONFRONTARE = [m for m in MARCHI if len(m) >= 6]

# Suffissi composti da due parti (es. "co.uk"): servono per trovare il dominio registrato
SUFFISSI_DOPPI = {"co.uk", "com.br", "com.au", "co.jp", "co.in", "gov.it", "edu.it", "com.cn", "org.uk"}

# Secondi livelli "generici": in roblox.com.ss il nome registrato è "roblox", non "com"
SECONDI_LIVELLI_GENERICI = {"com", "co", "net", "org", "gov", "edu", "ac", "or", "ne", "go", "gouv", "gob"}

# Servizi di hosting gratuito: chiunque può aprire un sito in pochi minuti, senza verifiche
HOSTING_GRATUITI = {
    "000webhostapp.com", "web.app", "firebaseapp.com", "weebly.com", "wixsite.com",
    "github.io", "blogspot.com", "netlify.app", "vercel.app", "pages.dev", "glitch.me",
    "ngrok.io", "ngrok-free.app", "herokuapp.com", "godaddysites.com", "webflow.io",
    "square.site", "duckdns.org", "replit.app", "workers.dev", "r2.dev", "framer.app",
    "gitbook.io", "trycloudflare.com", "contaboserver.net", "notion.site", "jimdosite.com",
    "mystrikingly.com", "carrd.co", "ipfs.io", "dweb.link",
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
    "num_trattini_nome": "Numero di trattini nel nome registrato del sito",
    "num_cifre_dominio": "Numero di cifre nel nome del sito",
    "num_cifre_nome": "Numero di cifre nel nome registrato del sito",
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
    "ha_punycode": "Il nome del sito contiene caratteri non latini (codifica punycode)",
    "punycode_misto": "Il nome del sito mescola lettere latine e caratteri di altri alfabeti che le imitano",
    "num_parole_sospette": "Numero di parole tipiche delle truffe (login, verifica, password...)",
    "marchio_fuori_posto": "Il nome di un marchio noto compare, ma il sito non è quello ufficiale",
    "marchio_storpiato": "Il nome del sito assomiglia molto a un marchio noto, con una lettera cambiata",
    "e_accorciatore": "L'indirizzo usa un servizio che accorcia i link e nasconde la destinazione",
    "hosting_gratuito": "Il sito è ospitato da un servizio gratuito dove chiunque può aprire pagine",
    "num_livelli_percorso": "Numero di cartelle nel percorso",
    "file_pericoloso": "L'indirizzo punta a un file scaricabile potenzialmente pericoloso",
}
NOMI_CARATTERISTICHE = list(DESCRIZIONI)

# Caratteristiche che valgono solo 0 (no) o 1 (sì): servono per mostrarle in modo leggibile
CARATTERISTICHE_SI_NO = {
    "dominio_e_ip", "usa_https", "ha_porta", "ha_chiocciola", "ha_doppio_slash", "tld_sospetto",
    "ha_punycode", "punycode_misto", "marchio_fuori_posto", "marchio_storpiato", "e_accorciatore",
    "hosting_gratuito", "file_pericoloso",
}

# Le caratteristiche usate dal modello di Machine Learning. Riguardano SOLO il dominio
# registrato (es. "unibo.it"): niente sottodomini, percorso, www o http/https, perché nel
# dataset di addestramento quelle parti contengono "scorciatoie" (vedi Tappa 4, parti 2 e 4).
CARATTERISTICHE_DOMINIO = [
    "lunghezza_nome_sito", "lunghezza_tld", "num_trattini_nome", "num_cifre_nome",
    "dominio_e_ip", "entropia_dominio", "max_consonanti_consecutive", "tld_sospetto",
    "ha_punycode", "num_parole_sospette", "marchio_fuori_posto",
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


def _distanza(a: str, b: str) -> int:
    """Distanza di Levenshtein: quante lettere bisogna cambiare, aggiungere o togliere per passare da a a b."""
    precedente = list(range(len(b) + 1))
    for i, lettera_a in enumerate(a, 1):
        attuale = [i]
        for j, lettera_b in enumerate(b, 1):
            attuale.append(min(precedente[j] + 1, attuale[j - 1] + 1, precedente[j - 1] + (lettera_a != lettera_b)))
        precedente = attuale
    return precedente[-1]


def _sostituisci_sosia(testo: str) -> str:
    """Rimette a posto i trucchi più comuni: 0 -> o, 1 -> l, rn -> m, vv -> w."""
    return testo.replace("0", "o").replace("1", "l").replace("rn", "m").replace("vv", "w")


def pezzi_storpiati(host: str) -> list[str]:
    """Le parti del nome QUASI uguali a un marchio noto (ma non uguali). Es. 'robiox' per 'roblox'.

    L'estensione (.com, .cloud, .co.uk...) NON viene confrontata: è scelta da un elenco fisso.
    """
    dominio = dominio_registrato(host)
    senza_estensione = host[: len(host) - len(dominio)] + dominio.split(".")[0]
    pezzi = [p for etichetta in senza_estensione.split(".") for p in etichetta.split("-") if len(p) >= 6]
    trovati = []
    for pezzo in pezzi:
        for marchio in MARCHI_DA_CONFRONTARE:
            if pezzo == marchio:
                continue
            if _sostituisci_sosia(pezzo) == marchio or (
                abs(len(pezzo) - len(marchio)) <= 1 and _distanza(pezzo, marchio) == 1
            ):
                trovati.append(pezzo)
                break
    return trovati


def marchio_storpiato(host: str) -> bool:
    return bool(pezzi_storpiati(host))


def _marchio_presente(marchio: str, parole: list[str]) -> bool:
    """Il marchio compare come parola o come INIZIO di parola ('posteitaliane', 'paypal-verifica').

    Per i marchi lunghi (6+ lettere) basta che compaia dentro una parola ('mypaypal').
    Così 'posted' non viene scambiato per 'poste' e 'pineapple' per 'apple'.
    """
    for parola in parole:
        if parola.startswith(marchio) or (len(marchio) >= 6 and marchio in parola):
            return True
    return False


def punycode_misto(host: str) -> bool:
    """True se un'etichetta punycode, decodificata, mescola lettere latine e caratteri di altri alfabeti.

    'xn--pypal-4ve' -> 'pаypal' (con una 'а' cirillica): misto, quindi sospetto.
    Un nome scritto TUTTO in cirillico o in thailandese invece è normale per gli utenti di quei paesi.
    """
    for etichetta in host.split("."):
        if not etichetta.startswith("xn--"):
            continue
        try:
            decodificata = etichetta.encode("ascii").decode("idna")
        except (UnicodeError, ValueError):
            return True  # codifica non valida: sospetta
        ha_latine = any("a" <= c <= "z" for c in decodificata)
        ha_altre = any(ord(c) > 127 and c.isalpha() for c in decodificata)
        if ha_latine and ha_altre:
            return True
    return False


def _e_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def dominio_registrato(host: str) -> str:
    """Da 'login.paypal.com.sito-falso.xyz' ricava 'sito-falso.xyz' (la parte che conta davvero).

    Gestisce anche le estensioni in due parti: 'roblox.com.ss' -> 'roblox.com.ss', 'bbc.co.uk' -> 'bbc.co.uk'.
    """
    parti = host.split(".")
    if len(parti) >= 3 and (
        ".".join(parti[-2:]) in SUFFISSI_DOPPI
        or (len(parti[-1]) == 2 and parti[-2] in SECONDI_LIVELLI_GENERICI)
    ):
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
    estensione = dominio.split(".", 1)[1] if "." in dominio else ""  # "bbc.co.uk" -> "co.uk"
    marchio_fuori_posto = 0
    parole_url = re.findall(r"[a-z0-9]+", url_minuscolo.split("://", 1)[-1])
    for marchio, nomi_ufficiali in MARCHI.items():
        if not _marchio_presente(marchio, parole_url):
            continue
        ufficiale = tld in ESTENSIONI_DI_MARCHIO or estensione in ESTENSIONI_RISERVATE or (
            nome_sito in nomi_ufficiali and estensione in ESTENSIONI_UFFICIALI
        )
        if not ufficiale:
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
        "num_trattini_nome": nome_sito.count("-"),
        "num_cifre_dominio": sum(c.isdigit() for c in host),
        "num_cifre_nome": sum(c.isdigit() for c in nome_sito),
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
        "punycode_misto": int(punycode_misto(host)),
        "num_parole_sospette": sum(p in url_minuscolo for p in PAROLE_SOSPETTE),
        "marchio_fuori_posto": marchio_fuori_posto,
        "marchio_storpiato": int(not e_ip and marchio_storpiato(host)),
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


def dominio_registrato_di(url: str) -> str:
    """Il dominio registrato di un URL: 'https://mail.google.com/x' -> 'google.com'. Gli IP restano IP."""
    host = host_normalizzato(url)
    return host if (not host or _e_ip(host)) else dominio_registrato(host)


def caratteristiche_dominio(url: str) -> dict:
    """Le caratteristiche del SOLO dominio registrato (sottodomini, percorso, www e http/https ignorati)."""
    host = dominio_registrato_di(url)
    if ":" in host:  # indirizzo IPv6, va scritto tra parentesi quadre
        host = f"[{host}]"
    tutte = estrai_caratteristiche("https://" + host)
    return {nome: tutte[nome] for nome in CARATTERISTICHE_DOMINIO}
