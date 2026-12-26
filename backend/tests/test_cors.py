"""CORS spento: le pagine di altri siti non leggono le risposte ne' mandano JSON.

Una POST senza corpo passa comunque: quella la ferma solo l'autenticazione.
"""
import pytest
from fastapi import status
from fastapi.testclient import TestClient

ALTRA_ORIGINE = "https://un-altro-sito.example"
ORIGINE_AMMESSA = "access-control-allow-origin"


@pytest.mark.parametrize(
    ("percorso", "stato"),
    [
        ("/menu/elenco-piatti", status.HTTP_200_OK),
        ("/openapi.json", status.HTTP_200_OK),
        ("/menu/settimane/2026-01-05", status.HTTP_404_NOT_FOUND),
    ],
)
def test_le_risposte_non_ammettono_altre_origini(
    client: TestClient, percorso: str, stato: int
) -> None:
    # L'header Origin e' indispensabile: il middleware CORS risponde solo a chi
    # lo manda, senza il test passerebbe anche con CORS aperto.
    risposta = client.get(percorso, headers={"Origin": ALTRA_ORIGINE})

    assert risposta.status_code == stato
    assert ORIGINE_AMMESSA not in risposta.headers


@pytest.mark.parametrize(
    ("metodo", "percorso"),
    [
        ("POST", "/menu/salva"),
        ("PUT", "/menu/modifica-piatto/1"),
        ("DELETE", "/menu/elimina-piatto/1"),
    ],
)
def test_la_richiesta_preliminare_di_scrittura_e_rifiutata(
    client: TestClient, metodo: str, percorso: str
) -> None:
    """Prima di una scrittura il browser chiede il permesso con OPTIONS."""
    risposta = client.options(
        percorso,
        headers={
            "Origin": ALTRA_ORIGINE,
            "Access-Control-Request-Method": metodo,
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert risposta.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
    assert ORIGINE_AMMESSA not in risposta.headers


def test_il_json_senza_content_type_e_rifiutato(client: TestClient) -> None:
    """Il browser manda questo corpo a un altro sito senza chiedere il permesso.

    Lo ferma FastAPI, che legge come JSON solo cio' che si dichiara tale
    (strict_content_type): senza, un altro sito potrebbe scrivere.
    """
    risposta = client.post("/menu", content="{}", headers={"Origin": ALTRA_ORIGINE})

    assert "content-type" not in risposta.request.headers
    assert risposta.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
