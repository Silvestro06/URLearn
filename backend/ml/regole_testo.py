"""Segnali di allarme nel TESTO di un'email o di un SMS (in italiano e in inglese).

Ogni categoria corrisponde a una tecnica di manipolazione usata dai truffatori
(urgenza, paura, avidità, richiesta di dati...). La descrizione mostrata all'utente cita
sempre le parole esatte trovate nel messaggio (fedeltà della spiegazione, RF-09). Le posizioni delle parole trovate
serviranno alla Tappa 6 per EVIDENZIARLE nel testo (RF-08).
"""
import re

# id -> (punti, descrizione per l'utente, elenco di espressioni da cercare)
CATEGORIE = {
    "urgenza": (
        10,
        "Il messaggio mette fretta, per non lasciarti il tempo di riflettere",
        [r"urgent[ei]", r"immediatamente", r"subito", r"entro (le )?\d+ ?(ore|h|giorni)", r"ultimo avviso",
         r"scade oggi", r"al più presto", r"senza indugio",
         r"urgent", r"immediately", r"within \d+ ?(hours|days)", r"final notice", r"act now", r"as soon as possible"],
    ),
    "minaccia": (
        12,
        "Il messaggio parla di blocchi, sospensioni o problemi di sicurezza, per spaventarti",
        [r"bloccat[oa]", r"(?<!\bin )sospes[oa]",  # "fattura in sospeso" = da pagare, non una minaccia
         r"disattivat[oa]", r"verrà (chiuso|chiusa|cancellat[oa])", r"limitat[oa]",
         r"accesso non autorizzato", r"attività sospett[ae]", r"sanzion[ei]",
         r"suspended", r"locked", r"deactivated", r"unauthori[sz]ed (access|activity)", r"unusual activity",
         r"will be (closed|terminated)"],
    ),
    "richiesta_dati": (
        15,
        "Il messaggio chiede di verificare, confermare o fornire dati personali o di accesso",
        [r"password", r"\bpin\b", r"codice (otp|di sicurezza|segreto)", r"credenziali", r"dati (della|della tua) carta",
         r"numero (della )?carta", r"\bcvv\b", r"verifica(re)? (il tuo|i tuoi|l'?) ?(account|conto|dati|identità)",
         r"aggiorna(re)? (i tuoi )?dati", r"conferma(re)? (i tuoi )?dati",
         r"verify your (account|identity)", r"confirm your (account|details|identity)", r"update your (account|details|information)",
         r"login details", r"credit card"],
    ),
    "esca_denaro": (
        10,
        "Il messaggio parla di soldi, premi o rimborsi per attirarti",
        [r"rimbors[oi]", r"hai vinto", r"vincitore", r"\bpremio\b", r"buono (regalo|sconto)", r"in omaggio", r"gratis",
         r"pacco in giacenza", r"spese di spedizione",
         r"refund", r"you (have )?won", r"\bwinner\b", r"\bprize\b", r"gift card", r"\bfree\b", r"claim (your|now)", r"lottery"],
    ),
    "invito_al_click": (
        8,
        "Il messaggio ti invita a cliccare un link o ad aprire un allegato",
        [r"clicca (qui|sul link|il link)", r"accedi (qui|al link|tramite il link)", r"apri (il link|l'allegato)",
         r"segui il link", r"tocca il link",
         r"click (here|the link|below)", r"log ?in (here|now)", r"open the attachment", r"follow the link"],
    ),
    "saluto_generico": (
        5,
        "Il messaggio non usa il tuo nome ma un saluto generico",
        [r"gentile cliente", r"caro cliente", r"gentile utente", r"caro utente", r"gentile titolare",
         r"dear (customer|user|client|member|account holder)", r"valued customer"],
    ),
}

ESPRESSIONE_LINK = re.compile(r"(https?://[^\s<>\"']+|www\.[^\s<>\"']+)", re.IGNORECASE)

# Compiliamo le espressioni una sola volta, all'avvio (è più veloce)
_COMPILATE = {
    codice: re.compile("|".join(f"(?:{e})" for e in espressioni), re.IGNORECASE)
    for codice, (_, _, espressioni) in CATEGORIE.items()
}


def estrai_link(testo: str) -> list[str]:
    """Tutti gli indirizzi web presenti nel testo (servono per analizzarli con il modello degli URL)."""
    return [link.rstrip(".,;:!?)") for link in ESPRESSIONE_LINK.findall(testo)]


def segnali_testo(testo: str) -> list[dict]:
    segnali = []
    for codice, (punti, descrizione, _) in CATEGORIE.items():
        trovate = list(_COMPILATE[codice].finditer(testo))
        if trovate:
            parole = sorted({m.group(0).lower() for m in trovate})
            segnali.append({
                "id": codice,
                "punti": punti,
                # La descrizione cita SEMPRE le parole trovate: così non può dire cose non vere (RF-09)
                "descrizione": f"{descrizione}: " + ", ".join(f"«{p}»" for p in parole),
                "parole": parole,
                "posizioni": [[m.start(), m.end()] for m in trovate],
            })
    return segnali
