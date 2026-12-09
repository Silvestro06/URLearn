"""Analisi combinata (RF-05): URL inserito, testo, e link trovati DENTRO il testo -> un unico verdetto."""
from backend.ml import analizzatore_testo, analizzatore_url
from collections import Counter

from backend.ml.caratteristiche_url import host_normalizzato
from backend.ml.mascheramento import maschera_dati_personali, maschera_url
from backend.ml.evidenziazioni import segmenta
from backend.ml.punteggio import SOGLIA_SOSPETTO, combina_punteggi, verdetto_da_punteggio
from backend.ml.regole_testo import ESPRESSIONE_LINK

MASSIMO_LINK_NEL_TESTO = 5  # oltre questo numero non analizziamo altri link (velocità, RNF-01)


def _segnale_modello(id_segnale: str, descrizione: str, origine: str) -> dict:
    """Segnale 'descrittivo' del modello: spiega il verdetto ma non aggiunge punti."""
    return {"id": id_segnale, "punti": 0, "descrizione": descrizione, "origine": origine}


def _link_nel_testo(testo: str, punteggi_link: dict) -> list[dict]:
    """Evidenzia nel testo i link analizzati e risultati almeno 'Sospetti'."""
    risultato = []
    for trovato in ESPRESSIONE_LINK.finditer(testo):
        link = trovato.group(0).rstrip(".,;:!?)")
        punteggio = punteggi_link.get(link)
        if punteggio is not None and punteggio >= SOGLIA_SOSPETTO:
            risultato.append({
                "inizio": trovato.start(), "fine": trovato.start() + len(link), "id": "link_sospetto",
                "descrizione": f"Questo link è stato analizzato a parte: rischio {punteggio}/100",
            })
    return risultato


def analizza(url: str | None, testo: str | None) -> dict:
    analisi_url = []  # coppie (origine, esito)
    indirizzi = []    # l'indirizzo analizzato, nello stesso ordine

    if url:
        analisi_url.append(("indirizzo inserito", analizzatore_url.analizza_url(url)))
        indirizzi.append(url)

    esito_testo = None
    if testo:
        esito_testo = analizzatore_testo.analizza_testo(testo)
        gia_visti = {host_normalizzato(url)} if url else set()
        link_unici = list(dict.fromkeys(esito_testo["link"]))[:MASSIMO_LINK_NEL_TESTO]
        for link in link_unici:
            if host_normalizzato(link) in gia_visti:
                continue
            gia_visti.add(host_normalizzato(link))
            try:
                analisi_url.append((f"link nel testo: {link}", analizzatore_url.analizza_url(link)))
                indirizzi.append(link)
            except ValueError:
                continue  # link scritto male: lo ignoriamo

    punteggi_url = [esito["punteggio"] for _, esito in analisi_url]
    punteggi_link = {indirizzo: esito["punteggio"] for (origine, esito), indirizzo in zip(analisi_url, indirizzi)
                     if origine.startswith("link nel testo")}
    punteggio_testo = esito_testo["punteggio"] if esito_testo else None
    punteggio, concordanza = combina_punteggi(punteggi_url, punteggio_testo)

    segnali = []
    for origine, esito in analisi_url:
        if esito["punteggio_dominio"] >= SOGLIA_SOSPETTO:
            segnali.append(_segnale_modello(
                "nome_sito_sospetto",
                "Il nome del sito ha caratteristiche tipiche dei siti truffa (valutazione del modello di IA)",
                origine,
            ))
        segnali += [{**s, "origine": origine} for s in esito["segnali"]]
    if esito_testo:
        if esito_testo["punteggio_modello"] >= SOGLIA_SOSPETTO:
            segnali.append(_segnale_modello(
                "contenuto_sospetto",
                "Il contenuto del messaggio somiglia a quello di messaggi truffa noti (valutazione del modello di IA)",
                "testo",
            ))
        segnali += [{**s, "origine": "testo"} for s in esito_testo["segnali"]]
    if concordanza:
        segnali.append({"id": "concordanza", "punti": 10, "origine": "analisi combinata",
                        "descrizione": "Sia il link sia il testo del messaggio sono sospetti"})

    spiegazione = {
        "url": [
            {
                "origine": origine,
                "indirizzo": indirizzo,
                "punteggio": esito["punteggio"],
                "punteggio_modello": esito["punteggio_dominio"],
                "punti_regole": esito["punti_regole"],
                "fattori_modello": esito["fattori_modello"],
                "segmenti": segmenta(indirizzo, esito["evidenziazioni"]),
            }
            for (origine, esito), indirizzo in zip(analisi_url, indirizzi)
        ],
        "testo": None if not esito_testo else {
            "punteggio": esito_testo["punteggio"],
            "punteggio_modello": esito_testo["punteggio_modello"],
            "punti_regole": esito_testo["punti_regole"],
            "frasi": esito_testo["frasi"],
            "segmenti": segmenta(testo, esito_testo.get("evidenziazioni", []) + _link_nel_testo(testo, punteggi_link)),
        },
        "bonus_concordanza": concordanza,
    }

    return {
        "punteggio": punteggio,
        "verdetto": verdetto_da_punteggio(punteggio),
        "punteggio_url": max(punteggi_url) if punteggi_url else None,
        "punteggio_testo": punteggio_testo,
        "segnali": segnali,
        "spiegazione": spiegazione,
    }


def maschera_input(url: str | None, testo: str | None) -> tuple[str | None, str | None, dict]:
    """Nasconde i dati personali in indirizzo e testo: è SEMPRE la prima operazione (RNF-16, RNF-17).

    Restituisce (url mascherato, testo mascherato, {tipo di dato nascosto: quanti}).
    Tutto ciò che viene dopo (controllo della cronologia, analisi, salvataggio, spiegazione
    dell'LLM, pagina) usa solo le versioni mascherate.
    """
    nascosti = Counter()
    if url:
        url, conteggi = maschera_url(url)
        nascosti.update(conteggi)
    if testo:
        testo, conteggi = maschera_dati_personali(testo)
        nascosti.update(conteggi)
    return url, testo, dict(nascosti)


def analizza_con_privacy(url: str | None, testo: str | None) -> tuple[dict, str | None, str | None, dict]:
    """Nasconde i dati personali e POI analizza (usata dagli script di valutazione in ml/).

    Restituisce (esito, url mascherato, testo mascherato, {tipo di dato nascosto: quanti}).
    """
    url, testo, nascosti = maschera_input(url, testo)
    return analizza(url, testo), url, testo, nascosti
