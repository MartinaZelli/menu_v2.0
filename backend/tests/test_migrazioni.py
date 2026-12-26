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
from src.database import (
    Base,
    IngredienteDB,
    MacroDB,
    PastoSalvatoDB,
    PiattoDB,
    SettimanaDB,
)
from src.ingredienti import RigaIngrediente
from src.migrazioni import configurazione
from src.ricette import ricette_dei_piatti

RADICE = Path(__file__).resolve().parent.parent
TESTA = "0007"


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
    esistono (la 0006 poi riempie catalogo e ricette).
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


# ------------------------------------------------- 0006: ricette del dataset

def _ricette(engine: Engine) -> dict[int, list[RigaIngrediente]]:
    """Le ricette lette dal codice dell'app: valida anche ogni riga con Pydantic."""
    with Session(engine) as sessione:
        return ricette_dei_piatti(sessione)


def _id_piatto(engine: Engine, nome: str, proteina: str | None) -> int:
    with Session(engine) as sessione:
        return sessione.scalars(select(PiattoDB.id).where(
            PiattoDB.nome == nome, PiattoDB.proteina == proteina)).one()


def test_la_0006_compila_le_ricette_di_tutti_i_piatti_del_dataset(engine_file: Engine) -> None:
    _migra(engine_file)

    ricette = _ricette(engine_file)
    assert set(ricette) == {p["id"] for p in PIATTI_DATA}
    with Session(engine_file) as sessione:
        nomi = [i.nome for i in sessione.scalars(select(IngredienteDB))]
    assert len(nomi) == len({n.strip().casefold() for n in nomi}), "ingredienti doppi"
    # Polpettone: una ricetta sola per le quattro proteine.
    polpettoni = [ricette[p["id"]] for p in PIATTI_DATA if p["nome"] == "Polpettone"]
    assert len(polpettoni) == 4 and all(r == polpettoni[0] for r in polpettoni)


def test_la_0006_corregge_il_dataset(engine_file: Engine) -> None:
    _migra(engine_file)

    with Session(engine_file) as sessione:
        chiavi = {(p.nome, p.proteina) for p in sessione.scalars(select(PiattoDB))}
    assert ("Vellutata di zucca con formaggio", "latticini") in chiavi
    assert ("Vellutata con formaggio", "latticini") not in chiavi
    assert ("Torta salata ricotta e spinaci", "latticini") in chiavi
    assert ("Torta salata ricotta e spinaci", "legumi") not in chiavi


def test_la_0006_rinomina_la_vellutata_senza_staccarla_dai_menu_salvati(
    engine_file: Engine,
) -> None:
    """Il caso del cluster: la vellutata vecchia e' usata in un menu salvato."""
    _migra(engine_file, "0005")
    vecchia = _id_piatto(engine_file, "Vellutata con formaggio", "latticini")
    with engine_file.begin() as connessione:
        connessione.exec_driver_sql(
            "INSERT INTO settimane (id, data_inizio) VALUES (1, '2026-12-07')")
        connessione.exec_driver_sql(
            "INSERT INTO pasti_salvati (settimana_id, giorno, momento, piatto_id) "
            f"VALUES (1, 'lunedi', 'cena', {vecchia})")

    _migra(engine_file)

    assert _id_piatto(engine_file, "Vellutata di zucca con formaggio", "latticini") == vecchia
    with Session(engine_file) as sessione:
        assert sessione.scalars(select(PastoSalvatoDB.piatto_id)).one() == vecchia


def test_la_0006_non_sovrascrive_una_ricetta_gia_scritta(engine_file: Engine) -> None:
    """Una ricetta corretta dall'utente prima della migrazione resta la sua."""
    _migra(engine_file, "0005")
    piatto = _id_piatto(engine_file, "Pasta pomodoro e mozzarella", "latticini")
    with engine_file.begin() as connessione:
        connessione.exec_driver_sql(
            "INSERT INTO ingredienti (id, nome, unita, dispensa) VALUES (1, 'pasta', 'g', 0)")
        connessione.exec_driver_sql(
            "INSERT INTO piatto_ingredienti (piatto_id, ingrediente_id, quantita) "
            f"VALUES ({piatto}, 1, 120)")

    _migra(engine_file)

    assert [(r.nome, r.quantita) for r in _ricette(engine_file)[piatto]] == [("pasta", 120)]
    with Session(engine_file) as sessione:
        paste = sessione.scalars(select(IngredienteDB).where(
            func.lower(IngredienteDB.nome) == "pasta")).all()
    assert len(paste) == 1, "'pasta' dell'utente e 'Pasta' della migrazione sono lo stesso"


def test_la_0006_salta_le_ricette_con_un_ingrediente_di_unita_diversa(
    engine_file: Engine,
) -> None:
    """Riusare 'Latte' in pezzi darebbe quantita' assurde nella lista della spesa."""
    _migra(engine_file, "0005")
    with engine_file.begin() as connessione:
        connessione.exec_driver_sql(
            "INSERT INTO ingredienti (nome, unita, dispensa) VALUES ('Latte', 'pz', 0)")

    _migra(engine_file)

    ricette = _ricette(engine_file)
    assert _id_piatto(engine_file, "Purè di patate", None) not in ricette
    assert _id_piatto(engine_file, "Patate al forno", None) in ricette
    with Session(engine_file) as sessione:
        latte = sessione.scalars(select(IngredienteDB).where(IngredienteDB.nome == "Latte")).one()
    assert latte.unita == "pz"


# ------------------------------------------------- 0007: contorno si'/no

def _contorni(engine: Engine) -> dict[tuple[str, str | None], bool | None]:
    with Session(engine) as sessione:
        return {(p.nome, p.proteina): p.vuole_contorno
                for p in sessione.scalars(select(PiattoDB))}


def test_la_0007_segna_gli_stessi_piatti_del_dataset(engine_file: Engine) -> None:
    """Migrazioni e popola_db.py sono due strade per lo stesso database."""
    _migra(engine_file)

    contorni = _contorni(engine_file)
    assert contorni == {(p["nome"], p["proteina"]): p.get("vuole_contorno")
                        for p in PIATTI_DATA}
    assert list(contorni.values()).count(False) == 47
    assert True not in contorni.values()


def test_la_0007_non_tocca_menu_salvati_ne_piatti_dell_utente(engine_file: Engine) -> None:
    """Database alla 0006 (il cluster con la 1.3.0) con un menu e un piatto dell'utente."""
    _migra(engine_file, "0006")
    zuppa = _id_piatto(engine_file, "Zuppa di legumi", "legumi")
    with engine_file.begin() as connessione:
        # Stesso nome della zuppa del dataset, a parte le maiuscole: non e' lei.
        connessione.exec_driver_sql(
            "INSERT INTO piatti (nome, proteina, tempo, adatto_al_lavoro, tipologia) "
            "VALUES ('zuppa di LEGUMI', 'legumi', 20, 1, 'primo')")
        connessione.exec_driver_sql(
            "INSERT INTO settimane (id, data_inizio) VALUES (1, '2026-12-07')")
        connessione.exec_driver_sql(
            "INSERT INTO pasti_salvati (settimana_id, giorno, momento, piatto_id) "
            f"VALUES (1, 'lunedi', 'cena', {zuppa})")

    _migra(engine_file)

    contorni = _contorni(engine_file)
    assert contorni[("Zuppa di legumi", "legumi")] is False
    assert contorni[("zuppa di LEGUMI", "legumi")] is None
    with Session(engine_file) as sessione:
        assert sessione.scalars(select(PastoSalvatoDB.piatto_id)).one() == zuppa


def test_la_0007_rispetta_una_scelta_gia_fatta(engine_file: Engine) -> None:
    """La colonna c'e' gia' (database adottato, o 0007 interrotta a meta')."""
    _migra(engine_file, "0006")
    with engine_file.begin() as connessione:
        connessione.exec_driver_sql("ALTER TABLE piatti ADD COLUMN vuole_contorno BOOLEAN")
        connessione.exec_driver_sql(
            "UPDATE piatti SET vuole_contorno = 1 WHERE nome = 'Caprese'")

    _migra(engine_file)

    contorni = _contorni(engine_file)
    assert contorni[("Caprese", "latticini")] is True
    assert contorni[("Minestra del prete", "uova")] is False
