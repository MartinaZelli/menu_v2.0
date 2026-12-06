"""Attesa che il database accetti connessioni.

Condivisa da popola_db.py e da src/migrazioni.py: entrambi partono spesso
insieme a MySQL (docker compose, Job, initContainer) e devono aspettarlo
invece di fallire al primo tentativo.

Sta in src/ e non nella radice per il vincolo 9 del CLAUDE.md: il Dockerfile
copia src/ per intero, mentre un modulo nella radice non entrerebbe
nell'immagine.
"""
import time

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.config import CONFIG


def attendi_database(engine: Engine, tentativi: int, attesa: int) -> bool:
    """Attende che il database accetti connessioni.

    Il nome conta: chiamandola test_* pytest la raccoglierebbe come test.
    """
    print(f"Inizializzazione database via {CONFIG.host}...")

    for i in range(tentativi):
        try:
            with engine.connect() as connection:
                # Eseguiamo una query di test per verificare la reale operatività
                connection.execute(text("SELECT 1"))
                print("Connessione stabilita con successo!")
                return True
        except Exception as e:  # noqa: BLE001 - qualunque errore qui significa "database non ancora pronto"
            # Si stampa anche la CLASSE dell'eccezione: distingue "il database
            # non e' ancora avviato" (OperationalError di rete, transitorio) da
            # "le credenziali sono sbagliate" o "il database non esiste", che
            # non sono transitori e continueranno a fallire fino all'ultimo
            # tentativo consumando tutto il tempo di attesa.
            print(f"Tentativo {i+1}/{tentativi}: DB su {CONFIG.host} non pronto... "
                  f"({type(e).__name__}: {e})")
            time.sleep(attesa)

    return False
