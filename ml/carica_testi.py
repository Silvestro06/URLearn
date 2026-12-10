"""Caricamento dei dataset di testi, uniformati in un'unica tabella: testo | phishing (0/1) | fonte.

Usato sia dall'esplorazione sia dall'addestramento, così i dati sono sempre preparati allo stesso modo.
Contiene anche la lettura e il controllo dei file di TEST in italiano (v1, v2 e il test finale v3).
"""
import csv
import difflib
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

from backend.ml.regole_testo import ESPRESSIONE_LINK

CARTELLA = Path("ml/datasets")

# file -> nome della fonte (dataset Zenodo 8339691, licenza CC BY 4.0)
FILE_EMAIL = {
    "Nazario_5.csv": "email Nazario (phishing) + email legittime",
    "Nigerian_5.csv": "email truffa 'nigeriana' + email legittime",
}
FILE_SMS = "SMSSpamCollection"  # UCI SMS Spam Collection (id 228)
FILE_SINTETICI = "testi_sintetici.csv"       # 1° giro, generati con Qwen da ml/genera_testi_sintetici.py
FILE_NOTIFICHE = "notifiche_sintetiche.csv"  # 2° giro (miglioramento), generati con Qwen da ml/genera_notifiche.py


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


def carica_sintetici(nome_file: str = FILE_SINTETICI,
                     fonte: str = "notifiche sintetiche (Qwen, 5 lingue)") -> pd.DataFrame:
    dati = pd.read_csv(CARTELLA / nome_file)
    return pd.DataFrame({"testo": dati["testo"].astype(str), "phishing": dati["phishing"].astype(int),
                         "fonte": fonte})


def carica_tutti(con_notifiche: bool = False) -> pd.DataFrame:
    """Tutti i dati di addestramento del modello del testo.

    con_notifiche: aggiunge le notifiche sintetiche del 2° giro. ESPERIMENTO SCARTATO (10 dicembre 2026):
    sui test di sviluppo ha peggiorato il sistema (test v2: phishing riconosciuti dall'80% al 60%,
    falsi allarmi dal 35% al 30%), quindi il modello finale NON le usa. Il file e il generatore restano
    per documentare l'esperimento, che si può ripetere con: python -m ml.addestra_modello_testo --con-notifiche
    """
    parti = [carica_email(nome, fonte) for nome, fonte in FILE_EMAIL.items()] + [carica_sms()]
    if (CARTELLA / FILE_SINTETICI).exists():
        parti.append(carica_sintetici())
    else:
        print(f"ATTENZIONE: {FILE_SINTETICI} non trovato: il modello non conoscerà le notifiche legittime")
    if con_notifiche:  # una FONTE separata, così (con i pesi bilanciati) conta quanto ciascuna delle altre
        if not (CARTELLA / FILE_NOTIFICHE).exists():
            raise SystemExit(f"{FILE_NOTIFICHE} non trovato (si crea con: python -m ml.genera_notifiche)")
        parti.append(carica_sintetici(FILE_NOTIFICHE, "notifiche di servizi (Qwen, 2° giro)"))
    dati = pd.concat(parti, ignore_index=True)
    dati = dati[dati["testo"].str.len() >= 10]                  # testi vuoti o quasi
    dati = dati.drop_duplicates(subset="testo").reset_index(drop=True)
    return dati


# ---------------------------------------------------------------- File di test in italiano
#
#   v1  testi_italiani.csv     scritto da Claude: usato per lo SVILUPPO
#   v2  testi_italiani_v2...   del team: test indipendente fino al 9 dicembre; ora si usa per lo SVILUPPO
#   v3  testi_italiani_v3...   del team: il TEST FINALE, "sigillato". Gli script lo usano solo con
#                              l'opzione --finale, UNA volta, quando il giro di miglioramento è finito.

CARTELLA_TEST = Path("ml/dati_test")
FILE_TEST_V1 = CARTELLA_TEST / "testi_italiani.csv"
NOME_TEST_V2 = "testi_italiani_v2"
NOME_TEST_V3 = "testi_italiani_v3"
REGISTRO_TEST_FINALE = CARTELLA_TEST / "registro_test_finale.txt"  # quando è stato usato il v3 (va su GitHub)
ESTENSIONI_TABELLE = (".csv", ".xlsx", ".xls")
SOMIGLIANZA_TESTI = 0.80   # oltre questa somiglianza (0-1) due messaggi sono "quasi doppioni"

_VALORI_PHISHING = {"1", "1.0", "sì", "si", "s", "yes", "y", "true", "vero", "phishing", "truffa", "p"}
_VALORI_LEGITTIMO = {"0", "0.0", "no", "n", "false", "falso", "legittimo", "sicuro", "l"}


def _nome_normalizzato(nome: str) -> str:
    """'Testi  italiani__V3.csv' -> 'testi_italiani_v3.csv': minuscole; spazi e trattini bassi ripetuti -> uno."""
    return re.sub(r"[\s_]+", "_", nome.lower())


def cerca_test(nome_test: str) -> Path | None:
    """Trova un file di test anche se il nome non è perfetto.

    Esempi accettati: testi_italiani_v3.csv, testi_italiani_v3.xlsx (Excel), testi_italiani_v3.csv.csv
    (doppia estensione), "Testi italiani v3.csv", testi_italiani__v3.csv (due trattini bassi).
    """
    if not CARTELLA_TEST.exists():
        return None
    candidati = [
        f for f in CARTELLA_TEST.iterdir()
        if f.is_file() and _nome_normalizzato(f.name).startswith(nome_test)
        and f.suffix.lower() in ESTENSIONI_TABELLE and not f.name.startswith("~$")  # ~$ = file temporaneo di Excel
    ]
    candidati.sort(key=lambda f: (f.suffix.lower() != ".csv", f.name))  # se ce ne sono più di uno, prima il CSV
    return candidati[0] if candidati else None


def cerca_test_v2() -> Path | None:
    return cerca_test(NOME_TEST_V2)


def cerca_test_v3() -> Path | None:
    return cerca_test(NOME_TEST_V3)


def file_di_test(finale: bool = False) -> list[Path]:
    """I file di test da usare.

    Normalmente v1 e v2: sono i test di SVILUPPO, su cui proviamo i miglioramenti.
    Con finale=True (opzione --finale) si aggiunge il v3, il test FINALE.
    """
    candidati = [FILE_TEST_V1, cerca_test_v2()] + ([cerca_test_v3()] if finale else [])
    return [f for f in candidati if f is not None and f.exists()]


def registra_uso_test_finale() -> str | None:
    """Annota nel registro che il test finale è stato usato.

    Restituisce la data del PRIMO uso se c'era già stato (None se questa è la prima volta).
    Il registro va su GitHub: dimostra quando il test finale è stato usato per la prima volta.
    """
    if REGISTRO_TEST_FINALE.exists():
        righe = REGISTRO_TEST_FINALE.read_text(encoding="utf-8").splitlines()
        prima_volta = righe[0].split(" ", 1)[0] if righe else "?"
    else:
        prima_volta = None
    with open(REGISTRO_TEST_FINALE, "a", encoding="utf-8") as registro:
        registro.write(f"{datetime.now().isoformat(timespec='minutes')} uso del test finale v3\n")
    return prima_volta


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
    si ferma con un messaggio che dice quale riga correggere. La colonna "riga" aggiunta qui
    è il numero di riga come lo vedi in Excel (la riga 1 è quella dei titoli).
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
    dati["riga"] = dati.index + 2
    return dati.reset_index(drop=True)


# ---------------------------------------------------------------- Controllo dei file di test
# python -m ml.carica_testi
# Controlla SOLO i dati (quanti messaggi, quanti con un link, doppioni): non usa nessun modello,
# quindi si può lanciare anche sul test finale senza "consumarlo".

def _semplificato(testo: str) -> str:
    return re.sub(r"\s+", " ", testo.lower()).strip()


def quasi_doppioni(dati: pd.DataFrame, precedenti: dict[str, pd.DataFrame]) -> list[tuple[int, str, int, float]]:
    """Messaggi molto simili (non per forza identici) a quelli di un file di test precedente.

    Restituisce (riga nel file, nome del file precedente, riga nel file precedente, somiglianza).
    Si stampano solo i NUMERI DI RIGA, mai i testi: così l'output si può condividere senza
    rivelare i messaggi del test finale.
    """
    trovati = []
    for _, voce in dati.iterrows():
        testo = _semplificato(voce["testo"])
        migliore = None
        for nome, altro in precedenti.items():
            for _, voce_altra in altro.iterrows():
                confronto = difflib.SequenceMatcher(None, testo, _semplificato(voce_altra["testo"]))
                if confronto.real_quick_ratio() < SOMIGLIANZA_TESTI or confronto.quick_ratio() < SOMIGLIANZA_TESTI:
                    continue  # controlli veloci: sicuramente non abbastanza simili
                somiglianza = confronto.ratio()
                if somiglianza >= SOMIGLIANZA_TESTI and (migliore is None or somiglianza > migliore[3]):
                    migliore = (int(voce["riga"]), nome, int(voce_altra["riga"]), somiglianza)
        if migliore:
            trovati.append(migliore)
    return trovati


def controlla_file_di_test():
    """python -m ml.carica_testi : controlla i file di test e dice cosa trova."""
    print(f"Cartella dei test: {CARTELLA_TEST.resolve()}")
    if CARTELLA_TEST.exists():
        print("File presenti:", ", ".join(sorted(f.name for f in CARTELLA_TEST.iterdir() if f.is_file())))
    for nome in (NOME_TEST_V2, NOME_TEST_V3):
        if cerca_test(nome) is None:
            print(f"\n!! {nome} NON trovato. Mettilo in {CARTELLA_TEST.resolve()} con un nome che inizi con "
                  f"'{nome}' (es. {nome}.csv oppure {nome}.xlsx).")

    precedenti = {}
    for percorso in file_di_test(finale=True):
        dati = carica_test_italiano(percorso)
        phishing, legittimi = int(dati["phishing"].sum()), int((dati["phishing"] == 0).sum())
        finale = " [TEST FINALE: sigillato fino alla fine del miglioramento]" if percorso == cerca_test_v3() else ""
        print(f"\n== {percorso.name}: {len(dati)} messaggi ({phishing} phishing, {legittimi} legittimi){finale}")
        for tipo, parte in dati.groupby("tipo"):
            print(f"   {tipo}: {int(parte['phishing'].sum())} phishing, {int((parte['phishing'] == 0).sum())} legittimi")
        con_link = dati["testo"].map(lambda t: bool(ESPRESSIONE_LINK.search(t)))
        print(f"   con un link (http... o www...): {int(con_link[dati['phishing'] == 1].sum())} phishing su {phishing}, "
              f"{int(con_link[dati['phishing'] == 0].sum())} legittimi su {legittimi}")
        doppioni = int(dati["testo"].duplicated().sum())
        if doppioni:
            print(f"   ATTENZIONE: {doppioni} messaggi ripetuti")
        if precedenti:
            simili = quasi_doppioni(dati, precedenti)
            if simili:
                quanti = "1 messaggio molto simile" if len(simili) == 1 else f"{len(simili)} messaggi molto simili"
                print(f"   ATTENZIONE: {quanti} a messaggi dei file precedenti:")
                for riga, nome_altro, riga_altra, somiglianza in simili:
                    print(f"      riga {riga} ~ {nome_altro} riga {riga_altra} (somiglianza {somiglianza:.0%})")
        for nome, quanti in (("phishing", phishing), ("legittimi", legittimi)):
            if 0 < quanti < 20:
                print(f"   NOTA: solo {quanti} {nome}: ogni errore sposta la percentuale di "
                      f"{100 / quanti:.0f} punti. Ne servirebbero almeno 20.")
        precedenti[percorso.name] = dati
    if REGISTRO_TEST_FINALE.exists():
        print(f"\nIl test finale è già stato usato: vedi {REGISTRO_TEST_FINALE.name}")


if __name__ == "__main__":
    controlla_file_di_test()
