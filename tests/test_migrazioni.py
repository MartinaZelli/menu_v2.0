"""Test delle migrazioni Alembic (src/migrations/).

Girano su un file SQLite per test (tmp_path), non in memoria: Alembic apre e
chiude connessioni, e un database in memoria sparirebbe con la prima.
Valgono gli stessi limiti di SQLite descritti in conftest.py: la verifica su
MySQL vero resta indispensabile.
"""
import os
import subprocess
import sys
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, event, func, inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from data_piatti import PIATTI_DATA
from popola_db import MACRO_DESIDERATE, sincronizza
from src.database import Base, MacroDB, PastoSalvatoDB, PiattoDB, SettimanaDB
from src.migrazioni import configurazione

RADICE = Path(__file__).resolve().parent.parent
TESTA = "0005"


@pytest.fixture
def engine_file(tmp_path: Path) -> Iterator[Engine]:
    motore = create_engine(f"sqlite:///{tmp_path / 'menu.db'}")

    # Come in conftest.py: senza questo SQLite ignora le foreign key, e il
    # test sul piatto usato in un menu salvato non potrebbe fallire.
    @event.listens_for(motore, "connect")
    def _abilita_foreign_key(dbapi_connection, connection_record) -> None:
        cursore = dbapi_connection.cursor()
        cursore.execute("PRAGMA foreign_keys=ON")
        cursore.close()

    yield motore
    motore.dispose()


def _migra(engine: Engine, destinazione: str = "head") -> None:
    with engine.begin() as connessione:
        cfg = configurazione()
        cfg.attributes["connection"] = connessione
        command.upgrade(cfg, destinazione)


def _torna_a(engine: Engine, destinazione: str) -> None:
    with engine.begin() as connessione:
        cfg = configurazione()
        cfg.attributes["connection"] = connessione
        command.downgrade(cfg, destinazione)


def _conta(engine: Engine, modello: type) -> int:
    with Session(engine) as sessione:
        return sessione.scalar(select(func.count()).select_from(modello)) or 0


def test_database_vuoto_arriva_alla_revisione_finale_con_il_dataset(engine_file: Engine) -> None:
    _migra(engine_file)

    with engine_file.connect() as connessione:
        assert MigrationContext.configure(connessione).get_current_revision() == TESTA
    assert _conta(engine_file, PiattoDB) == len(PIATTI_DATA)
    assert _conta(engine_file, MacroDB) == len(MACRO_DESIDERATE)

    # Gli id li assegna l'autoincremento: inserendo nell'ordine del dataset
    # devono coincidere con quelli di data_piatti.py.
    with Session(engine_file) as sessione:
        per_id = {p.id: p.nome for p in sessione.scalars(select(PiattoDB))}
    assert per_id == {p["id"]: p["nome"] for p in PIATTI_DATA}


def test_lo_schema_delle_migrazioni_coincide_con_i_modelli_orm(engine_file: Engine) -> None:
    """Se questo test fallisce, un modello e' cambiato senza una migrazione.

    compare_metadata e' lo stesso confronto che usa
    `alembic revision --autogenerate`: una lista vuota significa che il
    database creato dalle migrazioni e' quello che i modelli si aspettano.
    """
    _migra(engine_file)

    with engine_file.connect() as connessione:
        differenze = compare_metadata(MigrationContext.configure(connessione), Base.metadata)
    assert differenze == []


def test_adotta_un_database_creato_da_popola_senza_toccare_i_dati_utente(
    engine_file: Engine,
) -> None:
    """Il caso del laboratorio che passa da popola_db.py alle migrazioni.

    Database creato con create_all e popolato da sincronizza(), piu' un
    piatto aggiunto dall'interfaccia e usato in un menu salvato: proprio il
    piatto che popola_db.py tenterebbe di cancellare, fallendo.
    """
    Base.metadata.create_all(engine_file)
    sessione = sessionmaker(bind=engine_file)()
    try:
        sincronizza(sessione, PIATTI_DATA, MACRO_DESIDERATE)
        utente = PiattoDB(nome="Piatto dell'utente", proteina="legumi", stagione="generico",
                          tempo=20, adatto_al_lavoro=True, tipologia="unico")
        settimana = SettimanaDB(data_inizio=date(2026, 12, 14))
        sessione.add_all([utente, settimana])
        sessione.flush()
        sessione.add(PastoSalvatoDB(settimana_id=settimana.id, giorno="martedi",
                                    momento="pranzo", piatto_id=utente.id))
        sessione.commit()
    finally:
        sessione.close()

    _migra(engine_file)

    assert _conta(engine_file, PiattoDB) == len(PIATTI_DATA) + 1
    assert _conta(engine_file, MacroDB) == len(MACRO_DESIDERATE)
    assert _conta(engine_file, PastoSalvatoDB) == 1
    with Session(engine_file) as sessione:
        chiavi = [(p.nome, p.proteina) for p in sessione.scalars(select(PiattoDB))]
    assert len(chiavi) == len(set(chiavi)), "la migrazione ha duplicato dei piatti"
    assert ("Piatto dell'utente", "legumi") in chiavi


def test_rieseguire_le_migrazioni_non_cambia_nulla(engine_file: Engine) -> None:
    """E' cio' che succede a ogni riavvio del pod: l'initContainer rigira."""
    _migra(engine_file)
    _migra(engine_file)

    assert _conta(engine_file, PiattoDB) == len(PIATTI_DATA)
    assert _conta(engine_file, MacroDB) == len(MACRO_DESIDERATE)


def test_downgrade_fino_alla_base_e_ritorno(engine_file: Engine) -> None:
    _migra(engine_file)
    _torna_a(engine_file, "base")

    tabelle = set(inspect(engine_file).get_table_names()) - {"alembic_version"}
    assert tabelle == set()

    _migra(engine_file)
    assert _conta(engine_file, PiattoDB) == len(PIATTI_DATA)


def test_il_comando_esce_con_1_se_il_database_non_risponde() -> None:
    """Un initContainer che esce con 1 blocca l'avvio dell'app: e' voluto."""
    esito = subprocess.run(
        [sys.executable, "-m", "src.migrazioni"],
        capture_output=True, text=True, timeout=120, cwd=RADICE,
        env={**os.environ, "DB_HOST": "127.0.0.1", "DB_PORT": "1",
             "DB_RETRY_TENTATIVI": "1", "DB_RETRY_ATTESA": "0"},
    )

    assert esito.returncode == 1
    assert "Database alla revisione" not in esito.stdout


def test_la_0003_aggiunge_la_colonna_senza_toccare_i_pasti_salvati(engine_file: Engine) -> None:
    """Database fermo alla 0002 (lo stato del cluster con la 1.0.0) con un menu salvato.

    La colonna nuova compare vuota (NULL) e i pasti gia' salvati restano intatti.
    """
    _migra(engine_file, "0002")
    with engine_file.begin() as connessione:
        connessione.exec_driver_sql(
            "INSERT INTO settimane (id, data_inizio) VALUES (1, '2026-12-07')")
        connessione.exec_driver_sql(
            "INSERT INTO pasti_salvati (settimana_id, giorno, momento, piatto_id, nome_manuale) "
            "VALUES (1, 'lunedi', 'cena', NULL, 'Pizza')")

    _migra(engine_file)

    colonne = {c["name"] for c in inspect(engine_file).get_columns("pasti_salvati")}
    assert "proteina_manuale" in colonne
    with Session(engine_file) as sessione:
        pasto = sessione.scalars(select(PastoSalvatoDB)).one()
    assert (pasto.nome_manuale, pasto.proteina_manuale) == ("Pizza", None)


def test_la_0004_aggiunge_il_ruolo_e_i_vecchi_pasti_restano_pietanze(engine_file: Engine) -> None:
    """Database alla 0003 con un pasto salvato: dopo la 0004 il ruolo e' NULL (= pietanza)."""
    _migra(engine_file, "0003")
    with engine_file.begin() as connessione:
        connessione.exec_driver_sql(
            "INSERT INTO settimane (id, data_inizio) VALUES (1, '2026-12-07')")
        connessione.exec_driver_sql(
            "INSERT INTO pasti_salvati (settimana_id, giorno, momento, nome_manuale) "
            "VALUES (1, 'lunedi', 'cena', 'Pizza')")

    _migra(engine_file)

    with Session(engine_file) as sessione:
        pasto = sessione.scalars(select(PastoSalvatoDB)).one()
    assert (pasto.nome_manuale, pasto.ruolo) == ("Pizza", None)


def test_la_0005_aggiunge_ingredienti_e_lista_senza_toccare_i_menu_salvati(
    engine_file: Engine,
) -> None:
    """Database alla 0004 (il cluster con la 1.1.0) con un menu salvato.

    Dopo la 0005 le persone sono NULL (= PERSONE_DEFAULT) e le tabelle nuove
    esistono, vuote.
    """
    _migra(engine_file, "0004")
    with engine_file.begin() as connessione:
        connessione.exec_driver_sql(
            "INSERT INTO settimane (id, data_inizio) VALUES (1, '2026-12-07')")
        connessione.exec_driver_sql(
            "INSERT INTO pasti_salvati (settimana_id, giorno, momento, nome_manuale, ruolo) "
            "VALUES (1, 'lunedi', 'cena', 'Pizza', 'pietanza')")

    _migra(engine_file)

    tabelle = set(inspect(engine_file).get_table_names())
    assert {"ingredienti", "piatto_ingredienti", "pasto_ingredienti",
            "liste_spesa", "voci_lista_spesa"} <= tabelle
    with Session(engine_file) as sessione:
        pasto = sessione.scalars(select(PastoSalvatoDB)).one()
        settimana = sessione.scalars(select(SettimanaDB)).one()
    assert (pasto.nome_manuale, pasto.persone, settimana.persone) == ("Pizza", None, None)
