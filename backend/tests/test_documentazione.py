"""Documentazione delle API: Scalar, Swagger, e niente piu' pagine dal backend."""
from fastapi import status
from fastapi.testclient import TestClient

from src.documentazione import PERCORSO_SCALAR, SCALAR_JS_URL


def test_scalar_risponde_e_punta_allo_schema_openapi(client: TestClient) -> None:
    risposta = client.get(PERCORSO_SCALAR)

    assert risposta.status_code == status.HTTP_200_OK
    assert SCALAR_JS_URL in risposta.text
    assert "/openapi.json" in risposta.text


def test_swagger_e_lo_schema_restano_disponibili(client: TestClient) -> None:
    assert client.get("/docs").status_code == status.HTTP_200_OK
    assert client.get("/openapi.json").status_code == status.HTTP_200_OK


def test_redoc_e_spento(client: TestClient) -> None:
    assert client.get("/redoc").status_code == status.HTTP_404_NOT_FOUND


def test_il_backend_non_serve_piu_le_pagine(client: TestClient) -> None:
    """Le pagine arrivano dall'immagine del frontend.

    Se tornassero anche qui ci sarebbero due copie del frontend destinate a
    divergere.
    """
    for percorso in ("/", "/piatti.html", "/comune.js"):
        assert client.get(percorso).status_code == status.HTTP_404_NOT_FOUND, percorso
