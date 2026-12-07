"""Trasformazione della probabilità del modello in un punteggio 0-100 e in un verdetto."""

SOGLIA_SOSPETTO = 40    # da 40 a 69 -> "Sospetto"
SOGLIA_PERICOLOSO = 70  # da 70 a 100 -> "Pericoloso"


def probabilita_a_punteggio(p: float, soglia_sospetto: float, soglia_pericoloso: float) -> float:
    """Allinea le soglie del modello alla scala 0-100.

    La probabilità uguale alla soglia "Sospetto" del modello diventa 40,
    quella uguale alla soglia "Pericoloso" diventa 70. In mezzo, proporzionale.
    """
    p = min(max(p, 0.0), 1.0)
    if p < soglia_sospetto:
        return SOGLIA_SOSPETTO * p / soglia_sospetto
    if p < soglia_pericoloso:
        quota = (p - soglia_sospetto) / (soglia_pericoloso - soglia_sospetto)
        return SOGLIA_SOSPETTO + (SOGLIA_PERICOLOSO - SOGLIA_SOSPETTO) * quota
    quota = (p - soglia_pericoloso) / max(1 - soglia_pericoloso, 1e-9)
    return SOGLIA_PERICOLOSO + (100 - SOGLIA_PERICOLOSO) * quota


def verdetto_da_punteggio(punteggio: int) -> str:
    if punteggio >= SOGLIA_PERICOLOSO:
        return "Pericoloso"
    if punteggio >= SOGLIA_SOSPETTO:
        return "Sospetto"
    return "Sicuro"


BONUS_CONCORDANZA = 10  # link E testo sospetti insieme: le prove si rafforzano a vicenda


def punteggio_con_regole(punteggio_modello: float, segnali: list[dict]) -> int:
    """Punteggio del modello + punti delle regole, al massimo 100."""
    return min(100, round(punteggio_modello + sum(s["punti"] for s in segnali)))


def combina_punteggi(punteggi_url: list[int], punteggio_testo: int | None) -> tuple[int, bool]:
    """Un unico punteggio quando ci sono più analisi (RF-05).

    Regola: vale il punteggio PIÙ ALTO (basta un elemento pericoloso per rendere pericoloso
    il messaggio). Se sia un link sia il testo sono almeno 'Sospetti', si aggiunge un bonus.
    Restituisce (punteggio, bonus_applicato).
    """
    disponibili = list(punteggi_url) + ([punteggio_testo] if punteggio_testo is not None else [])
    if not disponibili:
        raise ValueError("Nessun punteggio da combinare")
    finale = max(disponibili)
    concordanza = (
        bool(punteggi_url) and punteggio_testo is not None
        and max(punteggi_url) >= SOGLIA_SOSPETTO and punteggio_testo >= SOGLIA_SOSPETTO
    )
    if concordanza:
        finale += BONUS_CONCORDANZA
    return min(100, finale), concordanza
