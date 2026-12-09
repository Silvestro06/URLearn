"""Caricamento dei dataset di testi, uniformati in un'unica tabella: testo | phishing (0/1) | fonte.

Usato sia dall'esplorazione sia dall'addestramento, così i dati sono sempre preparati allo stesso modo.
"""
import csv
from pathlib import Path

import pandas as pd

CARTELLA = Path("ml/datasets")

# file -> nome della fonte (dataset Zenodo 8339691, licenza CC BY 4.0)
FILE_EMAIL = {
    "Nazario_5.csv": "email Nazario (phishing) + email legittime",
    "Nigerian_5.csv": "email truffa 'nigeriana' + email legittime",
}
FILE_SMS = "SMSSpamCollection"  # UCI SMS Spam Collection (id 228)
FILE_SINTETICI = "testi_sintetici.csv"  # generati con Qwen da ml/genera_testi_sintetici.py


def colonne_disponibili(nome_file: str) -> list[str]:
    return list(pd.read_csv(CARTELLA / nome_file, nrows=0).columns)


def carica_email(nome_file: str, fonte: str) -> pd.DataFrame:
    dati = pd.read_csv(CARTELLA / nome_file, encoding_errors="replace", low_memory=False)
    dati.columns = [c.strip().lower() for c in dati.columns]
    if "body" not in dati.columns or "label" not in dati.columns:
        raise SystemExit(f"{nome_file}: mancano le colonne 'body' o 'label'. Colonne trovate: {list(dati.columns)}")
    oggetto = dati["subject"].fillna("").astype(str) if "subject" in dati.columns else ""
    testo = (oggetto + "\n" + dati["body"].fillna("").astype(str)).str.strip()
    return pd.DataFrame({"testo": testo, "phishing": dati["label"].astype(int), "fonte": fonte})


def carica_sms() -> pd.DataFrame:
    dati = pd.read_csv(CARTELLA / FILE_SMS, sep="\t", header=None, names=["etichetta", "testo"],
                       quoting=csv.QUOTE_NONE, encoding="utf-8", encoding_errors="replace")
    return pd.DataFrame({
        "testo": dati["testo"].astype(str).str.strip(),
        "phishing": (dati["etichetta"] == "spam").astype(int),  # attenzione: spam, non solo phishing
        "fonte": "SMS (spam/non spam)",
    })


def carica_sintetici() -> pd.DataFrame:
    dati = pd.read_csv(CARTELLA / FILE_SINTETICI)
    return pd.DataFrame({"testo": dati["testo"].astype(str), "phishing": dati["phishing"].astype(int),
                         "fonte": "notifiche sintetiche (Qwen, 5 lingue)"})


def carica_tutti() -> pd.DataFrame:
    parti = [carica_email(nome, fonte) for nome, fonte in FILE_EMAIL.items()] + [carica_sms()]
    if (CARTELLA / FILE_SINTETICI).exists():
        parti.append(carica_sintetici())
    else:
        print(f"ATTENZIONE: {FILE_SINTETICI} non trovato: il modello non conoscerà le notifiche legittime")
    dati = pd.concat(parti, ignore_index=True)
    dati = dati[dati["testo"].str.len() >= 10]                  # testi vuoti o quasi
    dati = dati.drop_duplicates(subset="testo").reset_index(drop=True)
    return dati


# ---------------------------------------------------------------- File di test in italiano

CARTELLA_TEST = Path("ml/dati_test")
FILE_TEST_V1 = CARTELLA_TEST / "testi_italiani.csv"   # 42 messaggi scritti da Claude (usati per lo sviluppo)
NOME_TEST_V2 = "testi_italiani_v2"                    # messaggi del team: il test INDIPENDENTE
ESTENSIONI_TABELLE = (".csv", ".xlsx", ".xls")

_VALORI_PHISHING = {"1", "1.0", "sì", "si", "s", "yes", "y", "true", "vero", "phishing", "truffa", "p"}
_VALORI_LEGITTIMO = {"0", "0.0", "no", "n", "false", "falso", "legittimo", "sicuro", "l"}


def cerca_test_v2() -> Path | None:
    """Trova il file del test v2 anche se il nome non è perfetto.

    Esempi accettati: testi_italiani_v2.csv, testi_italiani_v2.xlsx (Excel),
    testi_italiani_v2.csv.csv (doppia estensione), "Testi italiani v2.csv".
    """
    if not CARTELLA_TEST.exists():
        return None
    candidati = [
        f for f in CARTELLA_TEST.iterdir()
        if f.is_file() and f.name.lower().replace(" ", "_").startswith(NOME_TEST_V2)
        and f.suffix.lower() in ESTENSIONI_TABELLE and not f.name.startswith("~$")  # ~$ = file temporaneo di Excel
    ]
    candidati.sort(key=lambda f: (f.suffix.lower() != ".csv", f.name))  # se ce ne sono più di uno, prima il CSV
    return candidati[0] if candidati else None


def file_di_test() -> list[Path]:
    """I file di test disponibili: il v1 e, se c'è, il v2."""
    return [f for f in (FILE_TEST_V1, cerca_test_v2()) if f is not None and f.exists()]


def _leggi_tabella(percorso: Path) -> pd.DataFrame:
    if percorso.suffix.lower() in (".xlsx", ".xls"):
        try:
            return pd.read_excel(percorso)
        except ImportError:
            raise SystemExit("Per leggere i file Excel (.xlsx) serve la libreria openpyxl:\n"
                             "    python -m pip install openpyxl\n"
                             "oppure, in Excel, salva il file come 'CSV UTF-8 (delimitato da virgole)'.")
    # sep=None: riconosce da solo virgola o punto e virgola (Excel in italiano usa il ";").
    # Codifiche: UTF-8 (CSV UTF-8 di Excel) oppure Windows-1252 (il CSV "normale" di Excel in italiano).
    for codifica in ("utf-8-sig", "cp1252"):
        try:
            return pd.read_csv(percorso, sep=None, engine="python", encoding=codifica)
        except UnicodeDecodeError:
            continue
    raise SystemExit(f"{percorso.name}: non riesco a leggere il file. Salvalo da Excel come 'CSV UTF-8'.")


def _etichetta(valore) -> int | None:
    testo = str(valore).strip().lower()
    if testo in _VALORI_PHISHING:
        return 1
    if testo in _VALORI_LEGITTIMO:
        return 0
    return None


def carica_test_italiano(percorso: Path) -> pd.DataFrame:
    """Legge un file di test (colonne: testo, phishing, tipo) e controlla che sia scritto bene.

    Nella colonna "phishing" accetta 1/0, sì/no, phishing/legittimo. Se qualcosa non va,
    si ferma con un messaggio che dice quale riga correggere.
    """
    dati = _leggi_tabella(percorso)
    dati.columns = [str(c).strip().lower() for c in dati.columns]
    mancanti = {"testo", "phishing"} - set(dati.columns)
    if mancanti:
        raise SystemExit(f"{percorso.name}: mancano le colonne {sorted(mancanti)}. Colonne trovate: "
                         f"{list(dati.columns)}.\nLa prima riga del file deve contenere i titoli: testo, phishing, tipo")
    dati = dati.dropna(subset=["testo"])
    dati["testo"] = dati["testo"].astype(str).str.strip()
    dati = dati[dati["testo"] != ""]
    etichette = dati["phishing"].map(_etichetta)
    sbagliate = etichette[etichette.isna()]
    if len(sbagliate):
        righe = ", ".join(str(i + 2) for i in sbagliate.index[:10])  # +2: la riga dei titoli e la numerazione da 1
        raise SystemExit(f"{percorso.name}: nella colonna 'phishing' ci sono valori non validi alle righe {righe}.\n"
                         "Scrivi 1 per i messaggi di phishing e 0 per quelli legittimi.")
    dati["phishing"] = etichette.astype(int)
    if "tipo" not in dati.columns:
        dati["tipo"] = "?"
    dati["tipo"] = dati["tipo"].fillna("?").astype(str).str.strip().str.lower()
    return dati.reset_index(drop=True)


def controlla_file_di_test():
    """python -m ml.carica_testi : controlla i file di test e dice cosa trova."""
    print(f"Cartella dei test: {CARTELLA_TEST.resolve()}")
    if CARTELLA_TEST.exists():
        print("File presenti:", ", ".join(sorted(f.name for f in CARTELLA_TEST.iterdir() if f.is_file())))
    v2 = cerca_test_v2()
    if v2 is None:
        print(f"\n!! Test v2 NON trovato. Mettilo in {CARTELLA_TEST.resolve()} con un nome che inizi con "
              f"'{NOME_TEST_V2}' (es. {NOME_TEST_V2}.csv oppure {NOME_TEST_V2}.xlsx).")
    testi_v1 = set(carica_test_italiano(FILE_TEST_V1)["testo"]) if FILE_TEST_V1.exists() else set()
    for percorso in file_di_test():
        dati = carica_test_italiano(percorso)
        phishing, legittimi = int(dati["phishing"].sum()), int((dati["phishing"] == 0).sum())
        print(f"\n== {percorso.name}: {len(dati)} messaggi ({phishing} phishing, {legittimi} legittimi)")
        for tipo, parte in dati.groupby("tipo"):
            print(f"   {tipo}: {int(parte['phishing'].sum())} phishing, {int((parte['phishing'] == 0).sum())} legittimi")
        doppioni = int(dati["testo"].duplicated().sum())
        if doppioni:
            print(f"   ATTENZIONE: {doppioni} messaggi ripetuti")
        if percorso != FILE_TEST_V1:
            in_comune = len(set(dati["testo"]) & testi_v1)
            if in_comune:
                print(f"   ATTENZIONE: {in_comune} messaggi identici a quelli del test v1")
        for nome, quanti in (("phishing", phishing), ("legittimi", legittimi)):
            if 0 < quanti < 20:
                print(f"   NOTA: solo {quanti} {nome}: ogni errore sposta la percentuale di "
                      f"{100 / quanti:.0f} punti. Ne servirebbero almeno 20.")


if __name__ == "__main__":
    controlla_file_di_test()
