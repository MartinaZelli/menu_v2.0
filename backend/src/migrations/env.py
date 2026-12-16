"""Ambiente di Alembic: collega le migrazioni al database dell'applicazione.

Alembic esegue questo file a ogni comando (upgrade, downgrade, ...). Il suo
compito e' fornire una connessione e i metadati ORM, poi lanciare le
migrazioni dentro una transazione.

La connessione arriva in due modi:
- da config.attributes["connection"]: e' il caso di src/migrazioni.py e dei
  test, che aprono loro la connessione e la passano qui;
- altrimenti si crea un engine da DATABASE_URL (src/config.py), cosi' anche
  il comando `alembic` lanciato a mano usa le stesse variabili DB_* dell'app.

L'URL NON passa da alembic.ini / set_main_option di proposito: quel valore
viene interpretato da configparser, e una password con un "%" dentro
romperebbe la lettura con un errore incomprensibile.
"""
from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.engine import Connection

from src.config import DATABASE_URL
from src.database import Base


def _esegui_migrazioni(connessione: Connection) -> None:
    # target_metadata serve ad `alembic revision --autogenerate` e al test che
    # confronta le migrazioni con i modelli ORM (tests/test_migrazioni.py).
    context.configure(connection=connessione, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


def esegui_online() -> None:
    connessione = context.config.attributes.get("connection")
    if connessione is not None:
        _esegui_migrazioni(connessione)
        return

    engine = create_engine(DATABASE_URL, connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as nuova_connessione:
            _esegui_migrazioni(nuova_connessione)
            nuova_connessione.commit()
    finally:
        engine.dispose()


if context.is_offline_mode():
    # La modalita' offline genera SQL invece di eseguirlo. Non serve a questo
    # progetto: meglio un errore esplicito che un file SQL mai verificato.
    raise RuntimeError("Modalita' offline di Alembic non supportata: usare upgrade online.")

esegui_online()
