"""Inserimento di piu' piatti in una richiesta: tutti o nessuno."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.database import PiattoDB


def _riga(nome: str, proteina: str | None = "legumi", **altri: object) -> dict[str, object]:
    return {"nome": nome, "proteina": proteina, "stagione": "generico", "tempo": 20,
            "adatto_al_lavoro": True, "tipologia": "primo", **altri}


def test_inserisce_tutte_le_righe(client: TestClient, db_popolato: Session) -> None:
    prima = db_popolato.query(PiattoDB).count()
    righe = [_riga("Zuppa di farro"), _riga("Insalata di lenticchie"),
             _riga("Finocchi gratinati", proteina=None, tipologia="contorno")]

    risposta = client.post("/menu/aggiungi-piatti", json=righe)

    assert risposta.status_code == 200
    assert risposta.json()["inseriti"] == 3
    assert db_popolato.query(PiattoDB).count() == prima + 3
    contorno = db_popolato.query(PiattoDB).filter(PiattoDB.nome == "Finocchi gratinati").one()
    assert contorno.tipologia == "contorno"


def test_una_riga_non_valida_blocca_tutto(client: TestClient, db_popolato: Session) -> None:
    """La riga 1 ha una proteina inesistente: 422 con l'indice, e la riga 0 non entra."""
    prima = db_popolato.query(PiattoDB).count()
    righe = [_riga("Zuppa di farro"), _riga("Piatto strano", proteina="tofu")]

    risposta = client.post("/menu/aggiungi-piatti", json=righe)

    assert risposta.status_code == 422
    assert any(errore["loc"][:2] == ["body", 1] for errore in risposta.json()["detail"])
    assert db_popolato.query(PiattoDB).count() == prima


def test_nome_vuoto_e_tempo_negativo_sono_rifiutati(
    client: TestClient, db_popolato: Session,
) -> None:
    risposta = client.post("/menu/aggiungi-piatti",
                           json=[_riga("   "), _riga("Zuppa", tempo=-5)])

    assert risposta.status_code == 422
    righe_in_errore = {errore["loc"][1] for errore in risposta.json()["detail"]}
    assert righe_in_errore == {0, 1}


def test_duplicato_nel_batch_risponde_409(client: TestClient, db_popolato: Session) -> None:
    """Stesso (nome, proteina) in due righe, anche con maiuscole e spazi diversi."""
    prima = db_popolato.query(PiattoDB).count()
    righe = [_riga("Zuppa di farro"), _riga("Altro"), _riga(" zuppa di FARRO ")]

    risposta = client.post("/menu/aggiungi-piatti", json=righe)

    assert risposta.status_code == 409
    assert risposta.json()["detail"]["righe"] == [0, 2]
    assert db_popolato.query(PiattoDB).count() == prima


def test_duplicato_gia_in_archivio_risponde_409(client: TestClient, db_popolato: Session) -> None:
    esistente = db_popolato.query(PiattoDB).filter(PiattoDB.nome == "Sushi").one()
    prima = db_popolato.query(PiattoDB).count()
    righe = [_riga("Zuppa di farro"), _riga(esistente.nome, proteina=esistente.proteina)]

    risposta = client.post("/menu/aggiungi-piatti", json=righe)

    assert risposta.status_code == 409
    assert risposta.json()["detail"]["righe"] == [1]
    assert db_popolato.query(PiattoDB).count() == prima


def test_stesso_nome_con_proteina_diversa_e_ammesso(
    client: TestClient, db_popolato: Session,
) -> None:
    """La chiave e' la coppia (nome, proteina), come in popola_db e nella migrazione 0002."""
    righe = [_riga("Polpette", proteina="carne rossa"), _riga("Polpette", proteina="legumi")]

    assert client.post("/menu/aggiungi-piatti", json=righe).status_code == 200


def test_lista_vuota_risponde_422(client: TestClient, db_popolato: Session) -> None:
    assert client.post("/menu/aggiungi-piatti", json=[]).status_code == 422


def test_oltre_il_limite_di_righe_risponde_422(client: TestClient, db_popolato: Session) -> None:
    righe = [_riga(f"Piatto {i}") for i in range(101)]

    assert client.post("/menu/aggiungi-piatti", json=righe).status_code == 422


@pytest.mark.parametrize(("campo", "atteso"), [
    ({}, None), ({"vuole_contorno": False}, False), ({"vuole_contorno": True}, True),
])
def test_aggiungi_piatti_salva_la_spunta(
    client: TestClient, db_popolato: Session, campo: dict[str, object], atteso: bool | None,
) -> None:
    risposta = client.post("/menu/aggiungi-piatti", json=[_riga("Zuppa di farro", **campo)])

    assert risposta.status_code == 200
    [nuovo_id] = risposta.json()["ids"]
    assert db_popolato.get(PiattoDB, nuovo_id).vuole_contorno is atteso
