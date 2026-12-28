# URLearn

URLearn è una web app in italiano che riconosce i messaggi di phishing e spiega **perché** sono sospetti. Si incolla un link, il testo di un'email o di un SMS, oppure entrambi, e si ottiene:

- un **verdetto** (Sicuro, Sospetto, Pericoloso) con un punteggio di rischio da 0 a 100 e che cosa fare adesso;
- una **spiegazione**: un riassunto in parole semplici e, per ogni parte sospetta, il suo motivo;
- una **lezione** sul trucco usato in quel messaggio, con un esercizio.

La sezione Impara si può usare anche da sola: 14 lezioni in quattro aree, ognuna con qualcosa da provare.

I modelli girano sul proprio computer: nessun messaggio viene inviato a servizi esterni.

![La pagina dei risultati di URLearn](docs/immagini/risultato.png)

Versione 1.0, dicembre 2026. Progetto del corso di Ingegneria del Software, Politecnico di Bari, A.A. 2026/27, di Silvestro Adorante, Francesco Dibari e Giacomo Quaratino.

## Indice

1. [Avvio con Docker](#avvio-con-docker)
2. [Avvio senza Docker, per sviluppare](#avvio-senza-docker-per-sviluppare)
3. [Test](#test)
4. [Com'è organizzato il codice](#comè-organizzato-il-codice)
5. [Risultati](#risultati)
6. [Rifare i modelli e le prove](#rifare-i-modelli-e-le-prove)
7. [Impostazioni](#impostazioni)
8. [Privacy e sicurezza](#privacy-e-sicurezza)
9. [Licenze](#licenze)

## Avvio con Docker

**Che cosa serve**: [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows e macOS) oppure Docker Engine con il plugin Compose (Linux), circa 15 GB di spazio libero e una connessione a Internet per il primo avvio.

**1. I modelli addestrati.** Nella cartella `ml/models` devono esserci `modello_url.joblib` e `modello_testo.joblib`. Non sono su GitHub: nell'archivio della consegna sono già al loro posto. Chi parte dal repository li copia da lì, oppure li [addestra di nuovo](#rifare-i-modelli-e-le-prove).

**2. La scheda video (facoltativa).** Con una scheda NVIDIA le spiegazioni arrivano molto prima. Copia il file `.env.example` con il nome `.env` e togli il `#` dalla riga `COMPOSE_FILE` del tuo sistema operativo.

**3. L'avvio.** Dal terminale, nella cartella del progetto:

```
docker compose up -d --build
```

La prima volta servono parecchi minuti: Docker costruisce il server e scarica il modello linguistico (4,7 GB). Per vedere a che punto è:

```
docker compose ps
```

Quando `app` è `healthy`, apri **https://localhost**. Finché il modello linguistico non è pronto, al posto del suo riassunto compare una spiegazione automatica.

**4. L'avviso del browser.** Su `localhost` il certificato è creato sul momento da Caddy, quindi la prima volta il browser avvisa che non lo conosce. Si può proseguire dalle opzioni avanzate, oppure installare il certificato. Su Windows, da PowerShell:

```
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt caddy-root.crt
Import-Certificate -FilePath caddy-root.crt -CertStoreLocation Cert:\CurrentUser\Root
```

**Per fermare tutto**: `docker compose down`. La cronologia resta salvata.

## Avvio senza Docker, per sviluppare

Servono Python 3.12 e, per le spiegazioni in parole semplici, [Ollama](https://ollama.com/). Su Windows, da PowerShell:

```
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
ollama pull qwen2.5:7b
python -m uvicorn backend.main:app
```

Il sito risponde su http://127.0.0.1:8000 e la documentazione interattiva dell'API su http://127.0.0.1:8000/docs. Senza Ollama il sito funziona lo stesso, con la spiegazione automatica.

## Test

```
python -m pytest
```

I test sono 268, durano meno di 15 secondi e non hanno bisogno né dei modelli addestrati né di Ollama. GitHub li esegue a ogni pull request.

La prova di carico simula 10 persone per 3 minuti, con il sito già avviato:

```
python strumenti/prova_di_carico.py --indirizzo https://localhost
```

## Com'è organizzato il codice

| Cartella | Contenuto |
|---|---|
| `backend/` | Server FastAPI: API, database SQLite, controlli e sicurezza |
| `backend/ml/` | Analisi: caratteristiche, regole, modelli, spiegazioni, mascheramento dei dati personali |
| `frontend/` | Pagine del sito (HTML, CSS, JavaScript), caratteri, disegni e lezioni della sezione Impara |
| `ml/` | Addestramento e valutazione dei modelli; `ml/dati_test` contiene i messaggi di prova, `ml/models` i risultati |
| `strumenti/` | Prova di carico, preparazione dell'immagine Docker, archivio della consegna |
| `tests/` | Test automatici |
| `docs/` | Relazione, diagrammi UML, risultati delle prove di carico |

Il percorso di un'analisi: il server nasconde i dati personali, valuta link e testo con due modelli e con regole leggibili, combina i punteggi e risponde. La spiegazione si prepara in sottofondo: il modello linguistico riceve solo i fatti già calcolati, e un controllore scarta le frasi che non corrispondono a quei fatti.

## Risultati

Prova finale del 10 dicembre 2026 e prove di carico del 14 dicembre 2026.

| Misura | Obiettivo | Risultato |
|---|---|---|
| Truffe riconosciute, 60 messaggi italiani mai usati prima | almeno 90% | 96,7% (29 su 30) |
| Falsi allarmi sugli stessi messaggi | al massimo 5% | **23,3% (7 su 30): non raggiunto** |
| Truffe riconosciute dal solo link | almeno 90% | **53,4%: non raggiunto** |
| Falsi allarmi dal solo link | al massimo 5% | **6,5%: non raggiunto** |
| Frasi della spiegazione fedeli ai fatti | almeno 90% | 98% (248 su 253) |
| Verdetto con 10 utenti insieme, 95° percentile | al massimo 3 s | 0,18 s |
| Spiegazione con 10 utenti insieme, la più lenta | al massimo 10 s | 8,8 s |

URLearn va usato come secondo parere, non come filtro automatico: segnala troppi messaggi legittimi che parlano di soldi, codici e consegne. I limiti sono discussi nel capitolo 6 della relazione.

## Rifare i modelli e le prove

I dati vanno scaricati nella cartella `ml/datasets`, che non è su GitHub:

| File | Fonte |
|---|---|
| `PhiUSIIL_Phishing_URL_Dataset.csv` | UCI Machine Learning Repository, n. 967 |
| `SMSSpamCollection` | UCI Machine Learning Repository, n. 228 |
| `Nazario_5.csv`, `Nigerian_5.csv` | Zenodo, n. 8339691 |
| `tranco_domini.csv` | Tranco, lista 8PN5V |
| `tranco_sottodomini.csv` | Tranco, lista con i sottodomini |
| `openphish_AAAA-MM-GG.txt` | https://openphish.com/feed.txt, scaricato in quella data |
| `testi_sintetici.csv` | Creato da `python -m ml.genera_testi_sintetici`; quello usato da noi è nell'archivio della consegna |

Addestramento:

```
python -m ml.addestra_modello_url
python -m ml.addestra_modello_testo
```

Valutazione:

```
python -m ml.valuta_indipendente --feed openphish_2026-12-10.txt --seed 13 --tranco-id 8PN5V
python -m ml.valuta_messaggi --finale
python -m ml.valuta_spiegazioni --finale
```

Semi casuali, versioni delle librerie, parametri e risultati di ogni prova sono nei file JSON di `ml/models`. Il file `ml/dati_test/registro_test_finale.txt` annota quando è stato usato il test finale.

## Impostazioni

Tutte le impostazioni stanno fuori dal codice, nel file `.env`. L'elenco completo, con spiegazioni e valori predefiniti, è in `.env.example`. Le più utili:

| Impostazione | Significato | Valore predefinito |
|---|---|---|
| `URLEARN_ANALISI_PER_MINUTO` | Analisi al minuto per persona | 10 |
| `URLEARN_ANALISI_PER_MINUTO_IP` | Analisi al minuto per indirizzo IP | 60 |
| `URLEARN_GIORNI_CONSERVAZIONE` | Giorni prima della cancellazione automatica | 90 |
| `URLEARN_LLM_TIMEOUT` | Secondi concessi al modello linguistico | 8 |

## Privacy e sicurezza

- Email, numeri di telefono, IBAN, carte, codici fiscali, codici numerici e nomi vengono nascosti prima dell'analisi e del salvataggio.
- I siti dei link non vengono mai visitati: si guarda solo com'è scritto l'indirizzo.
- Non c'è registrazione: un codice casuale in un cookie collega la cronologia al browser. I dati si cancellano a mano o da soli dopo 90 giorni.
- Le connessioni sono solo in HTTPS, e dall'esterno risponde soltanto Caddy.

## Licenze

I disegni del sito sono originali. I caratteri Atkinson Hyperlegible Next, Atkinson Hyperlegible Mono e Bowlby One hanno la licenza SIL Open Font License 1.1, riportata in `frontend/fonts/LICENZA-OFL.txt`.

Le librerie usate sono open source: FastAPI, Pydantic, LightGBM, pytest e Ollama (MIT); Starlette, Uvicorn, scikit-learn, pandas, NumPy e PyTorch (BSD); sentence-transformers, il modello MiniLM, Qwen2.5 7B e Caddy (Apache 2.0). SQLite è di pubblico dominio. I dataset restano soggetti alle condizioni delle rispettive fonti.
