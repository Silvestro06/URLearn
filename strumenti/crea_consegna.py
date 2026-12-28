"""Crea l'archivio .zip della consegna finale di URLearn.

CHE COSA SERVE PRIMA
1. Nella cartella "consegna" del progetto (non va su GitHub) devono esserci questi tre file:
       consegna/Relazione_finale_URLearn.pdf
       consegna/Presentazione_URLearn.pptx
       consegna/Video_demo_URLearn.mp4
2. Tutte le modifiche al codice devono essere salvate su Git, unite al ramo principale e
   inviate su GitHub: nell'archivio finisce la versione salvata, non quella ancora aperta nell'editor.

COME SI USA (dalla cartella principale del progetto)
       python strumenti/crea_consegna.py
   Se manca qualcosa lo script si ferma e dice che cosa. Per una prova generale, che crea
   comunque un archivio (con "PROVA" nel nome), aggiungi --prova.

CHE COSA CREA: consegna/URLearn_consegna_finale.zip
       1_Relazione/  2_Presentazione/  3_Video_demo/
       4_Codice_sorgente/urlearn/   il codice salvato su Git, più i modelli addestrati
       5_Link_repository.txt        l'indirizzo e la versione esatta del codice consegnato

Usa solo la libreria standard di Python e Git: non serve installare niente.
"""
import argparse
import io
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
CARTELLA = RADICE / "consegna"
REPOSITORY = "https://github.com/Silvestro06/URLearn"
NOME = "URLearn_consegna_finale"

# (cartella nell'archivio, come comincia il nome del file, estensione)
DOCUMENTI = [
    ("1_Relazione", "Relazione", ".pdf"),
    ("2_Presentazione", "Presentazione", ".pptx"),
    ("3_Video_demo", "Video", ".mp4"),
]
CODICE = "4_Codice_sorgente/urlearn"

# File che non sono su GitHub ma servono a chi riceve l'archivio
MODELLI = ["ml/models/modello_url.joblib", "ml/models/modello_testo.joblib"]          # per avviare il sito
DATI_CREATI_DA_NOI = ["ml/datasets/testi_sintetici.csv", "ml/datasets/notifiche_sintetiche.csv"]  # non si scaricano

# Parti che non devono MAI finire nell'archivio: impostazioni locali, cronologia, ambiente virtuale
VIETATI = (".db", ".pyc")   # e il file .env
SEGNAPOSTO = {"frontend/privacy.html": ["[indirizzo email del progetto]", "[nome del team e dell'università]"]}
# File della prima interfaccia, sostituita nella versione 1.0
VECCHI = ["frontend/analisi.html", "frontend/js/analisi.js", "frontend/js/app.js"]
GRANDE_MB = 100   # oltre questa dimensione conviene controllare il limite del sito di consegna


def git(*argomenti: str, binario: bool = False):
    esito = subprocess.run(["git", *argomenti], cwd=RADICE, capture_output=True, check=False)
    if esito.returncode != 0:
        raise RuntimeError(esito.stderr.decode("utf-8", "replace").strip() or f"git {argomenti[0]} non riuscito")
    return esito.stdout if binario else esito.stdout.decode("utf-8", "replace").rstrip()


def trova_documento(inizio: str, estensione: str) -> tuple[Path | None, str]:
    trovati = [f for f in sorted(CARTELLA.glob("*")) if f.is_file()
               and f.name.lower().startswith(inizio.lower()) and f.suffix.lower() == estensione]
    if len(trovati) == 1:
        return trovati[0], ""
    if not trovati:
        return None, f"nella cartella consegna manca il file {inizio}...{estensione}"
    return None, f"nella cartella consegna ci sono {len(trovati)} file {inizio}...{estensione}: lasciane uno solo"


def controlla_git() -> tuple[list[str], str, str]:
    """I problemi trovati, il ramo e il codice della versione (commit) che verrà consegnata."""
    problemi = []
    ramo, versione = git("rev-parse", "--abbrev-ref", "HEAD"), git("rev-parse", "HEAD")
    if ramo not in ("main", "master"):
        problemi.append(f"sei sul ramo {ramo}: unisci le modifiche e torna al ramo principale (git switch main)")
    modificati = git("status", "--porcelain")
    if modificati:
        elenco = ", ".join(riga[3:] for riga in modificati.splitlines()[:5])
        problemi.append(f"ci sono modifiche non salvate su Git ({elenco}): fai git add e git commit")
    try:
        git("fetch", "--quiet", "origin")
        if git("rev-parse", f"origin/{ramo}") != versione:
            problemi.append("la versione su GitHub è diversa da quella sul computer: fai git pull, poi git push")
    except RuntimeError as errore:
        problemi.append(f"non riesco a confrontare il codice con GitHub ({errore.args[0].splitlines()[0]})")
    return problemi, ramo, versione


def controlla_segnaposto() -> list[str]:
    problemi = []
    for nome, testi in SEGNAPOSTO.items():
        file = RADICE / nome
        contenuto = file.read_text(encoding="utf-8") if file.is_file() else ""
        problemi += [f"in {nome} c'è ancora il segnaposto {t}: scrivi il testo vero" for t in testi if t in contenuto]
    return problemi


def crea(archivio: Path, documenti: list[tuple[str, Path]], ramo: str, versione: str) -> None:
    with zipfile.ZipFile(archivio, "w", zipfile.ZIP_DEFLATED) as uscita:
        for cartella, file in documenti:
            # Il video è già compresso: si copia così com'è, molto più in fretta
            modo = zipfile.ZIP_STORED if file.suffix.lower() == ".mp4" else zipfile.ZIP_DEFLATED
            uscita.write(file, f"{cartella}/{file.name}", compress_type=modo)
        # Il codice: esattamente i file salvati su Git, niente di più
        with zipfile.ZipFile(io.BytesIO(git("-c", "core.autocrlf=false", "archive", "--format=zip", "HEAD", binario=True))) as codice:
            for voce in codice.infolist():
                if not voce.is_dir():
                    uscita.writestr(f"{CODICE}/{voce.filename}", codice.read(voce))
        for nome in MODELLI + DATI_CREATI_DA_NOI:
            if (RADICE / nome).is_file():
                uscita.write(RADICE / nome, f"{CODICE}/{nome}")
        uscita.writestr("5_Link_repository.txt", (
            f"Repository Git di URLearn\r\n{REPOSITORY}\r\n\r\n"
            f"Ramo: {ramo}\r\nVersione consegnata (commit): {versione}\r\n"
            f"Pagina di questa versione: {REPOSITORY}/tree/{versione}\r\n"
            f"Archivio creato il {datetime.now():%d/%m/%Y alle %H:%M}\r\n"))


def ricontrolla(archivio: Path) -> tuple[list[str], dict[str, tuple[int, int]]]:
    """Riapre l'archivio: è integro? contiene file che non dovrebbero esserci? quanto pesa ogni parte?"""
    with zipfile.ZipFile(archivio) as zip_finale:
        rovinato = zip_finale.testzip()
        problemi = [f"il file {rovinato} è rovinato"] if rovinato else []
        parti: dict[str, tuple[int, int]] = {}
        for voce in zip_finale.infolist():
            nome = voce.filename.rsplit("/", 1)[-1]
            if nome == ".env" or nome.endswith(VIETATI) or "/.venv/" in voce.filename:
                problemi.append(f"nell'archivio c'è un file che non va consegnato: {voce.filename}")
            parte = voce.filename.split("/", 1)[0]
            quanti, peso = parti.get(parte, (0, 0))
            parti[parte] = (quanti + 1, peso + voce.compress_size)
    return problemi, parti


def main() -> int:
    argomenti = argparse.ArgumentParser(description="Crea l'archivio della consegna finale")
    argomenti.add_argument("--prova", action="store_true", help="crea l'archivio anche se manca qualcosa")
    scelte = argomenti.parse_args()

    print("1. Controllo che ci sia tutto...")
    try:
        problemi, ramo, versione = controlla_git()
    except (RuntimeError, FileNotFoundError) as errore:
        print(f"   ERRORE: Git non risponde ({errore}). Apri il terminale nella cartella del progetto.")
        return 1
    documenti = []
    for cartella, inizio, estensione in DOCUMENTI:
        file, problema = trova_documento(inizio, estensione)
        if file:
            documenti.append((cartella, file))
        else:
            problemi.append(problema)
    problemi += [f"manca il modello addestrato {nome}" for nome in MODELLI if not (RADICE / nome).is_file()]
    problemi += [f"{nome} è della vecchia interfaccia: eliminalo (git rm {nome}) e fai git commit"
                 for nome in VECCHI if (RADICE / nome).exists()]
    problemi += controlla_segnaposto()

    for problema in problemi:
        print(f"   DA SISTEMARE: {problema}")
    if problemi and not scelte.prova:
        print("\nL'archivio non è stato creato. Sistema i punti qui sopra e riprova"
              " (oppure aggiungi --prova per una prova generale).")
        return 1
    if not problemi:
        print("   Tutto a posto.")

    CARTELLA.mkdir(exist_ok=True)
    archivio = CARTELLA / f"{NOME}{'_PROVA' if problemi else ''}.zip"
    print("2. Creo l'archivio...")
    crea(archivio, documenti, ramo, versione)

    print("3. Lo riapro e lo ricontrollo...")
    difetti, parti = ricontrolla(archivio)
    for difetto in difetti:
        print(f"   ERRORE: {difetto}")
    if difetti:
        archivio.unlink()
        print("\nL'archivio è stato eliminato: risolvi gli errori e riprova.")
        return 1

    for parte in sorted(parti):
        quanti, peso = parti[parte]
        print(f"   {parte:24s} {quanti:4d} file   {peso / 1_000_000:8.1f} MB")
    totale = archivio.stat().st_size / 1_000_000
    print(f"\nFatto: {archivio.relative_to(RADICE)} ({totale:.1f} MB), versione {versione[:7]}")
    if totale > GRANDE_MB:
        print(f"È più grande di {GRANDE_MB} MB: controlla il limite del sito di consegna."
              " Di solito il peso è tutto nel video: si può ridurre registrando in 1080p invece che in 4K.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
