"""Test del generatore delle notifiche sintetiche (senza chiamare davvero l'LLM)."""
from collections import Counter

from ml import genera_notifiche as gn


def test_combinazioni_bilanciate_e_sempre_nello_stesso_ordine():
    elenco = gn.combinazioni()
    assert len(elenco) == 384 and elenco == gn.combinazioni()
    classi = Counter(phishing for *_, phishing in elenco)
    assert classi == {0: 192, 1: 192}                                   # tante legittime quante truffe
    lingue = Counter(lingua for _, _, lingua, _, _ in elenco)
    assert lingue["italiano"] == 256 and all(lingue[l] == 32 for l in gn.ALTRE_LINGUE)
    # ogni argomento ha notifiche legittime CON link e truffe SENZA urgenza: è il cuore del secondo giro
    for argomento in gn.ARGOMENTI:
        stili = {(stile, phishing) for a, stile, _, _, phishing in elenco if a == argomento}
        assert (gn.STILI_LEGITTIMI[1], 0) in stili and (gn.STILI_PHISHING[2], 1) in stili


def test_richiesta_all_llm():
    richiesta = gn.prompt(gn.ARGOMENTI[0], gn.STILI_LEGITTIMI[1], "italiano", "SMS", 0)
    assert "LEGITTIMO" in richiesta and "[link]" in richiesta and gn.STILI_LEGITTIMI[1] in richiesta
    assert "PHISHING" in gn.prompt(gn.ARGOMENTI[0], gn.STILI_PHISHING[0], "inglese", "email", 1)


def test_pulizia_delle_risposte():
    assert gn.pulisci('"Il tuo codice è 123456. Non condividerlo."\nNota: il messaggio è inventato.') == \
        "Il tuo codice è 123456. Non condividerlo."
    assert gn.pulisci("Ecco un esempio di SMS: il tuo pacco è in consegna.") is None   # premessa dell'LLM
    assert gn.pulisci("Ok") is None                                                     # troppo corto
