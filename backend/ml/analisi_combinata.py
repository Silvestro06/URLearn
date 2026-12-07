"""Analisi combinata (RF-05): URL inserito, testo, e link trovati DENTRO il testo -> un unico verdetto."""
from backend.ml import analizzatore_testo, analizzatore_url
from backend.ml.caratteristiche_url import host_normalizzato
from backend.ml.punteggio import SOGLIA_SOSPETTO, combina_punteggi, verdetto_da_punteggio

MASSIMO_LINK_NEL_TESTO = 5  # oltre questo numero non analizziamo altri link (velocità, RNF-01)


def _segnale_modello(id_segnale: str, descrizione: str, origine: str) -> dict:
    """Segnale 'descrittivo' del modello: spiega il verdetto ma non aggiunge punti."""
    return {"id": id_segnale, "punti": 0, "descrizione": descrizione, "origine": origine}


def analizza(url: str | None, testo: str | None) -> dict:
    analisi_url = []  # coppie (origine, esito)

    if url:
        analisi_url.append(("indirizzo inserito", analizzatore_url.analizza_url(url)))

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
            except ValueError:
                continue  # link scritto male: lo ignoriamo

    punteggi_url = [esito["punteggio"] for _, esito in analisi_url]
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

    return {
        "punteggio": punteggio,
        "verdetto": verdetto_da_punteggio(punteggio),
        "punteggio_url": max(punteggi_url) if punteggi_url else None,
        "punteggio_testo": punteggio_testo,
        "segnali": segnali,
    }
