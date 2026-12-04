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
