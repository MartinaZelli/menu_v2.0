"""Applica le migrazioni dello schema (Alembic) al database configurato.

Uso, dalla radice del progetto (nell'immagine: WORKDIR /app):

    python3 -m src.migrazioni

E' il passo che nel cluster gira come initContainer, PRIMA che parta l'app:
porta il database all'ultima revisione di src/migrations/versions/ e termina.
Rispetto a popola_db.py non allinea i dati al dataset: le migrazioni dei
dati inseriscono solo cio' che manca, quindi i piatti aggiunti
dall'interfaccia non vengono mai cancellati.

Codici di uscita: 0 riuscito, 1 fallito. Un initContainer che esce con 1
blocca l'avvio del pod e viene ritentato da Kubernetes: un database a meta'
migrazione non riceve mai il codice nuovo.

La configurazione di Alembic e' costruita qui in Python invece che in un file
alembic.ini nella radice: il Dockerfile copia src/ per intero ma elenca uno
per uno i file della radice (vincolo 9 del CLAUDE.md).
"""
import logging
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine

from src.attesa_db import attendi_database
from src.config import CONFIG, DATABASE_URL, leggi_int, stampa_diagnostica, verifica_o_esci

CARTELLA_MIGRAZIONI = Path(__file__).resolve().parent / "migrations"


def configurazione() -> Config:
    """Configurazione di Alembic senza alembic.ini.

    Per lanciare a mano altri comandi (history, current, revision):
        python3 -c "from alembic import command; from src.migrazioni import \\
            configurazione; command.history(configurazione())"
    """
    cfg = Config()
    cfg.set_main_option("script_location", str(CARTELLA_MIGRAZIONI))
    return cfg


def main() -> None:
    # Senza alembic.ini nessuno configura il logging, e Alembic tacerebbe:
    # le righe "Running upgrade 0001 -> 0002" sono proprio cio' che serve
    # leggere in `kubectl logs`.
    logging.basicConfig(level=logging.INFO, format="[migrazioni] %(message)s")

    stampa_diagnostica(CONFIG)
    verifica_o_esci(CONFIG)

    tentativi = leggi_int("DB_RETRY_TENTATIVI", 30)
    attesa = leggi_int("DB_RETRY_ATTESA", 5)
    engine = create_engine(DATABASE_URL, connect_args={"connect_timeout": 3})
    try:
        if not attendi_database(engine, tentativi, attesa):
            print(f"[migrazioni] Database non raggiungibile dopo {tentativi} tentativi "
                  f"({tentativi * attesa} secondi).")
            sys.exit(1)

        # engine.begin(): la transazione viene confermata solo se upgrade
        # termina senza eccezioni. Attenzione: in MySQL ogni CREATE/ALTER
        # TABLE conferma da solo (implicit commit), quindi una migrazione di
        # schema fallita a meta' NON viene annullata del tutto. Per questo
        # ogni revisione deve essere piccola e, se possibile, rieseguibile.
        with engine.begin() as connessione:
            cfg = configurazione()
            cfg.attributes["connection"] = connessione
            command.upgrade(cfg, "head")
            revisione = MigrationContext.configure(connessione).get_current_revision()
    except Exception as e:  # noqa: BLE001 - confine del processo: ogni errore deve diventare exit(1)
        print(f"[migrazioni] Errore: {type(e).__name__}: {e}")
        sys.exit(1)
    finally:
        engine.dispose()

    # Riga stabile, cercata dalle verifiche: non cambiarne il testo.
    print(f"[migrazioni] Database alla revisione {revisione}.")


if __name__ == "__main__":
    main()
