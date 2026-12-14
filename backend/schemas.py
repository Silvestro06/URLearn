"""Forma dei dati che entrano ed escono dalle API (con le regole di validazione)."""
from urllib.parse import urlparse

from pydantic import BaseModel, field_validator, model_validator

from backend.sicurezza import ha_caratteri_di_controllo, togli_caratteri_di_controllo

URL_MAX = 2048
TESTO_MAX = 5000
TESTO_MIN = 10


class RichiestaAnalisi(BaseModel):
    url: str | None = None
    testo: str | None = None
    # RF-14: se lo stesso contenuto è già nella cronologia, il server mostra il risultato salvato.
    # Con forza_nuova = true rifà comunque l'analisi (pulsante "Analizza di nuovo").
    forza_nuova: bool = False

    @field_validator("url")
    @classmethod
    def controlla_url(cls, valore):
        if valore is None or valore.strip() == "":
            return None
        valore = valore.strip()
        if len(valore) > URL_MAX:
            raise ValueError(f"L'indirizzo è troppo lungo (massimo {URL_MAX} caratteri).")
        if " " in valore:
            raise ValueError("L'indirizzo non può contenere spazi.")
        if ha_caratteri_di_controllo(valore):  # RNF-14: caratteri invisibili, mai presenti in un indirizzo vero
            raise ValueError("L'indirizzo contiene caratteri non validi.")
        if "://" not in valore:
            valore = "https://" + valore
        parti = urlparse(valore)
        if parti.scheme not in ("http", "https"):
            raise ValueError("L'indirizzo deve iniziare con http:// oppure https://.")
        if not parti.hostname or "." not in parti.hostname:
            raise ValueError("Questo non sembra un indirizzo web valido (es. https://www.esempio.it).")
        return valore

    @field_validator("testo")
    @classmethod
    def controlla_testo(cls, valore):
        if valore is None:
            return None
        valore = togli_caratteri_di_controllo(valore).strip()  # RNF-14: via i caratteri invisibili
        if valore == "":
            return None
        if len(valore) < TESTO_MIN:
            raise ValueError(f"Il testo è troppo corto (almeno {TESTO_MIN} caratteri).")
        if len(valore) > TESTO_MAX:
            raise ValueError(f"Il testo è troppo lungo (massimo {TESTO_MAX} caratteri).")
        return valore

    @model_validator(mode="after")
    def almeno_un_campo(self):
        if self.url is None and self.testo is None:
            raise ValueError("Inserisci un indirizzo web, un testo, oppure entrambi.")
        return self


class Segnale(BaseModel):
    id: str
    punti: int
    descrizione: str
    origine: str | None = None            # "indirizzo inserito", "testo", "link nel testo: ..."
    parole: list[str] = []                # parole trovate nel testo (per i segnali del testo)
    posizioni: list[list[int]] = []       # dove si trovano nel testo: [inizio, fine]


class Segmento(BaseModel):
    testo: str                 # un pezzo di testo o di indirizzo
    motivi: list[str] = []     # perché è evidenziato (vuoto = testo normale)
    descrizioni: list[str] = []


class FattoreModello(BaseModel):
    caratteristica: str
    descrizione: str
    valore: str
    effetto: str               # "aumenta il rischio" o "riduce il rischio"
    forza: str                 # "forte", "medio" o "debole"
    contributo: float          # valore SHAP


class FraseSospetta(BaseModel):
    testo: str
    punti: int                 # di quanto la frase fa salire il punteggio del modello


class SpiegazioneUrl(BaseModel):
    origine: str
    indirizzo: str
    punteggio: int
    punteggio_modello: int
    punti_regole: int
    fattori_modello: list[FattoreModello] = []
    segmenti: list[Segmento] = []


class SpiegazioneTesto(BaseModel):
    punteggio: int
    punteggio_modello: int
    punti_regole: int
    frasi: list[FraseSospetta] = []
    segmenti: list[Segmento] = []


class Spiegazione(BaseModel):
    url: list[SpiegazioneUrl] = []
    testo: SpiegazioneTesto | None = None
    bonus_concordanza: bool = False


class RisultatoAnalisi(BaseModel):
    id: int                # numero dell'analisi nel database
    creata_il: str         # data e ora del salvataggio
    verdetto: str          # "Sicuro", "Sospetto" o "Pericoloso"
    punteggio: int         # da 0 a 100
    url: str | None
    testo: str | None
    punteggio_url: int | None = None      # punteggio dei link (il più alto), se ce ne sono
    punteggio_testo: int | None = None    # punteggio del testo, se c'è
    segnali: list[Segnale] = []
    spiegazione: Spiegazione | None = None
    dati_nascosti: dict[str, int] = {}               # dati personali nascosti, es. {"telefono": 1}
    descrizione_dati_nascosti: str | None = None      # es. "1 numero di telefono"
    # Stato della spiegazione dell'assistente, che arriva dopo: "in_preparazione", "pronta",
    # "interrotta" (il server si era fermato) o "non_richiesta" (analisi fatte prima della Tappa 7)
    spiegazione_llm_stato: str = "in_preparazione"
    avviso: str | None = None
    da_cronologia: bool = False   # RF-14: true = risultato SALVATO, mostrato senza rifare l'analisi


class VoceCronologia(BaseModel):
    id: int
    creata_il: str
    verdetto: str
    punteggio: int
    url: str | None
    testo: str | None


class PaginaCronologia(BaseModel):
    """Una pagina della cronologia (RF-12)."""
    voci: list[VoceCronologia]
    totale: int        # quante analisi rispettano i filtri, in tutte le pagine
    pagina: int        # la pagina mostrata (la prima è 1)
    pagine: int        # quante pagine ci sono in tutto
    per_pagina: int


class EsitoSvuotamento(BaseModel):
    eliminate: int     # quante analisi sono state eliminate (RF-15)


class SpiegazioneAssistente(BaseModel):
    """La spiegazione in parole semplici (Tappa 7). Si chiede con GET /api/analyses/{id}/spiegazione."""
    stato: str                         # "in_preparazione" oppure "pronta"
    fonte: str | None = None           # "assistente IA" oppure "testo automatico"
    frasi: list[str] = []
    consiglio: str | None = None
    frasi_scartate: int = 0            # frasi dell'LLM scartate dal controllore (RF-09)
