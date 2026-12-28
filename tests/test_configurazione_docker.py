"""Controlli sulla configurazione di Docker e Caddy (Tappa 10c).

Non avviano Docker: leggono i file e controllano le scelte di sicurezza, così nessuno le cambia
per sbaglio senza accorgersene.
"""
import re
from pathlib import Path

import pytest

from backend import sicurezza
from strumenti import prepara_docker

yaml = pytest.importorskip("yaml")

CARTELLA = Path(__file__).parent.parent
COMPOSE = yaml.safe_load((CARTELLA / "compose.yaml").read_text(encoding="utf-8"))
CADDYFILE = (CARTELLA / "Caddyfile").read_text(encoding="utf-8")


def test_dal_computer_si_entra_solo_da_caddy():                 # RNF-12: tutto passa da HTTPS
    con_porte = {nome for nome, servizio in COMPOSE["services"].items() if servizio.get("ports")}
    assert con_porte == {"caddy"}


def test_tls_solo_dalla_versione_1_2():                         # RNF-12
    assert re.search(r"protocols\s+tls1\.2\s+tls1\.3", CADDYFILE)


def test_caddy_e_server_hanno_lo_stesso_limite_di_grandezza():  # RNF-14
    assert re.search(r"max_size\s+64KB", CADDYFILE)
    assert sicurezza.CORPO_MASSIMO == 64 * 1024


def test_in_docker_il_cookie_viaggia_solo_cifrato():
    ambiente = COMPOSE["services"]["app"]["environment"]
    assert str(ambiente["URLEARN_COOKIE_SECURE"]).lower() == "true"
    assert ambiente["URLEARN_OLLAMA_URL"] == "http://ollama:11434"


def test_ollama_e_bloccato_sull_immagine_provata():              # RNF-23: riproducibilità
    for servizio in ("ollama", "ollama-modello"):
        assert "0.40.22@sha256:" in COMPOSE["services"][servizio]["image"]


def test_l_immagine_non_contiene_dati_personali_ne_impostazioni_locali():   # RNF-15, RNF-16
    righe = (CARTELLA / ".dockerignore").read_text(encoding="utf-8").splitlines()
    escluse = {riga.strip() for riga in righe if riga.strip() and not riga.startswith("#")}
    for voce in (".env", "data", "*.db", ".venv", "ml/datasets"):
        assert voce in escluse


def test_senza_modelli_la_costruzione_si_ferma_con_un_messaggio_chiaro(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(prepara_docker, "MODELLI", tmp_path)
    assert prepara_docker.main() == 1
    assert "mancano i modelli" in capsys.readouterr().out
